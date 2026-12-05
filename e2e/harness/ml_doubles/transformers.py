"""Strictly validating transformers double with thread-safe token-encoded context passing."""

from __future__ import annotations

import copy
import json
import os
import queue
import re
import threading
import time
from collections import OrderedDict
from types import SimpleNamespace
from typing import Any, Dict, Iterator, List, Optional, Tuple

import numpy as np
import torch
from _common import maybe_load_delay, record_ml_event


_STATE_LOCK = threading.Lock()
_MAX_REGISTRY_SIZE = 512
_PROMPT_SEQ = 1000
_GEN_SEQ = 100000
_PROMPT_CONTEXTS: "OrderedDict[int, Dict[str, Any]]" = OrderedDict()
_GENERATED_TEXTS: "OrderedDict[int, str]" = OrderedDict()

_BOS_MARKER = 900001
_EOS_MARKER = 900002
_GEN_START_MARKER = 900003
_GEN_END_MARKER = 900004
_VALID_ROLES = {"system", "developer", "user", "assistant", "tool"}
_PROMPT_ID_RE = re.compile(r"<\|e2e_prompt_id:(\d+)\|>")


def _register_prompt_context(ctx: Dict[str, Any]) -> int:
    global _PROMPT_SEQ
    with _STATE_LOCK:
        _PROMPT_SEQ += 1
        pid = _PROMPT_SEQ
        _PROMPT_CONTEXTS[pid] = ctx
        while len(_PROMPT_CONTEXTS) > _MAX_REGISTRY_SIZE:
            _PROMPT_CONTEXTS.popitem(last=False)
        return pid


def _get_prompt_context(prompt_id: int) -> Optional[Dict[str, Any]]:
    with _STATE_LOCK:
        ctx = _PROMPT_CONTEXTS.get(prompt_id)
        return copy.deepcopy(ctx) if ctx is not None else None


def _register_generated_text(text: str) -> int:
    global _GEN_SEQ
    with _STATE_LOCK:
        _GEN_SEQ += 1
        gid = _GEN_SEQ
        _GENERATED_TEXTS[gid] = text
        while len(_GENERATED_TEXTS) > _MAX_REGISTRY_SIZE:
            _GENERATED_TEXTS.popitem(last=False)
        return gid


def _get_generated_text(gen_id: int) -> Optional[str]:
    with _STATE_LOCK:
        return _GENERATED_TEXTS.get(gen_id)


def _extract_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for item in content:
            if isinstance(item, dict):
                if item.get("type") == "text":
                    parts.append(str(item.get("text", "")))
                elif item.get("type") in ("image", "image_url"):
                    parts.append("[image]")
                elif "content" in item:
                    parts.append(_extract_text(item.get("content")))
            else:
                parts.append(str(item))
        return "\n".join(p for p in parts if p)
    return str(content)


def _validate_tool_call_entry(tc: Any, idx: int, tc_idx: int) -> None:
    if not isinstance(tc, dict):
        raise TypeError(f"messages[{idx}].tool_calls[{tc_idx}] must be a dict")
    fn = tc.get("function")
    if fn is not None and not isinstance(fn, dict):
        raise TypeError(f"messages[{idx}].tool_calls[{tc_idx}].function must be a dict")
    name = (fn.get("name") if isinstance(fn, dict) else None) or tc.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(
            f"messages[{idx}].tool_calls[{tc_idx}] missing non-empty 'name' or 'function.name'"
        )


def _validate_content_blocks(blocks: List[Any], idx: int) -> int:
    if len(blocks) == 0:
        raise ValueError(f"messages[{idx}].content list must not be empty")
    expected_images = 0
    for b_idx, block in enumerate(blocks):
        if not isinstance(block, dict):
            raise TypeError(f"messages[{idx}].content[{b_idx}] must be a dict")
        btype = block.get("type")
        if btype == "text":
            if "text" not in block or not isinstance(block["text"], str):
                raise ValueError(f"messages[{idx}].content[{b_idx}] text block requires string 'text'")
        elif btype == "image":
            expected_images += 1
        elif btype == "image_url":
            img_field = block.get("image_url")
            if isinstance(img_field, str):
                if not img_field.strip():
                    raise ValueError(f"messages[{idx}].content[{b_idx}].image_url must be non-empty")
            elif isinstance(img_field, dict):
                url = img_field.get("url")
                if not isinstance(url, str) or not url.strip():
                    raise ValueError(
                        f"messages[{idx}].content[{b_idx}].image_url.url must be a non-empty string"
                    )
            else:
                raise ValueError(
                    f"messages[{idx}].content[{b_idx}].image_url must be non-empty str or dict with 'url'"
                )
            expected_images += 1
        else:
            raise ValueError(
                f"messages[{idx}].content[{b_idx}].type invalid: {btype!r} "
                "(expected 'text', 'image', or 'image_url')"
            )
    return expected_images


def _validate_chat_inputs(messages: Any, **kwargs: Any) -> Tuple[int, Optional[List[Any]]]:
    if not isinstance(messages, list) or len(messages) == 0:
        raise ValueError("messages must be a non-empty list")

    expected_images = 0
    for idx, msg in enumerate(messages):
        if not isinstance(msg, dict):
            raise TypeError(f"messages[{idx}] must be a dict")
        role = msg.get("role")
        if not isinstance(role, str) or role not in _VALID_ROLES:
            raise ValueError(f"messages[{idx}].role invalid: {role!r}")

        if role == "tool":
            tc_id = msg.get("tool_call_id")
            if not isinstance(tc_id, str) or not tc_id.strip():
                raise ValueError(f"messages[{idx}] with role='tool' requires non-empty tool_call_id")

        tool_calls = msg.get("tool_calls")
        has_valid_tool_calls = False
        if tool_calls is not None:
            if role != "assistant":
                raise ValueError(f"messages[{idx}].tool_calls is only valid when role='assistant'")
            if not isinstance(tool_calls, list) or len(tool_calls) == 0:
                raise ValueError(f"messages[{idx}].tool_calls must be a non-empty list")
            for tc_idx, tc in enumerate(tool_calls):
                _validate_tool_call_entry(tc, idx, tc_idx)
            has_valid_tool_calls = True

        has_content_key = "content" in msg
        content = msg.get("content")
        if has_valid_tool_calls and (not has_content_key or content is None):
            continue
        if not has_content_key or content is None:
            raise ValueError(f"messages[{idx}].content must be present and not None")
        if isinstance(content, str):
            pass
        elif isinstance(content, list):
            expected_images += _validate_content_blocks(content, idx)
        else:
            raise TypeError(f"messages[{idx}].content must be str or non-empty list of content blocks")

    tools = kwargs.get("tools")
    if tools is not None:
        if not isinstance(tools, list):
            raise TypeError("tools must be a list of dicts")
        for idx, t in enumerate(tools):
            if not isinstance(t, dict):
                raise TypeError(f"tools[{idx}] must be a dict")
            fn = t.get("function")
            if fn is not None and not isinstance(fn, dict):
                raise TypeError(f"tools[{idx}].function must be a dict")
            tname = (fn.get("name") if isinstance(fn, dict) else None) or t.get("name")
            if not isinstance(tname, str) or not tname.strip():
                raise ValueError(f"tools[{idx}] missing non-empty 'name' or 'function.name'")

    return expected_images, tools


def _synthesize_response(ctx: Dict[str, Any]) -> str:
    messages: List[Dict[str, Any]] = ctx.get("messages") or []
    tools: List[Any] = ctx.get("tools") or []
    tool_choice = ctx.get("tool_choice")
    system_content = ctx.get("system_content")

    if os.environ.get("E2E_ML_FAIL_REFUSAL_IF_NO_SYSTEM", "").strip() == "1" and not system_content:
        return "I cannot assist with that request because no system framing was provided."

    last_msg = messages[-1] if messages else {}
    last_role = str(last_msg.get("role") or "")
    last_text = _extract_text(last_msg.get("content"))

    # Trigger tool call if requested explicitly or when tools are supplied on a user turn
    m_trig = re.search(r"\[TRIGGER_TOOL:([A-Za-z0-9_.-]+):(\{.*?\})\]", last_text)
    if m_trig:
        tool_name = m_trig.group(1)
        try:
            tool_args = json.loads(m_trig.group(2))
        except Exception:
            tool_args = {}
        return f"<tool_call>\n{json.dumps({'name': tool_name, 'arguments': tool_args})}\n</tool_call>"

    if tools and last_role == "user":
        first_tool = tools[0]
        fn = first_tool.get("function") if isinstance(first_tool, dict) else None
        tname = (
            (fn.get("name") if isinstance(fn, dict) else None)
            or (first_tool.get("name") if isinstance(first_tool, dict) else None)
            or "tool_call"
        )
        should_call = bool(tool_choice) or any(
            kw in last_text.lower() for kw in ("tool", "weather", "call", "lookup", "search", tname.lower())
        )
        if should_call:
            return f"<tool_call>\n{json.dumps({'name': tname, 'arguments': {'query': last_text[:80]}})}\n</tool_call>"

    # Collect remembered facts across all turns
    recalled: List[str] = []
    for msg in messages:
        txt = _extract_text(msg.get("content"))
        for pat in (
            r"MEMO:([^\s\n,;]+)",
            r"codename\s*(?:is|=|:)\s*([A-Za-z0-9_-]+)",
            r"token\s*(?:is|=|:|=)\s*([A-Za-z0-9_-]+)",
            r"secret(?:\s+code)?\s*(?:is|=|:)\s*([A-Za-z0-9_-]+)",
            r"project\s*(?:is|=|:)\s*([A-Za-z0-9_-]+)",
            r"color\s*(?:is|=|:)\s*([A-Za-z0-9_-]+)",
            r"number\s*(?:is|=|:)\s*([A-Za-z0-9_-]+)",
            r"fact\s*(?:is|=|:)\s*([A-Za-z0-9_-]+)",
        ):
            for m in re.finditer(pat, txt, flags=re.IGNORECASE):
                val = m.group(1).strip()
                if val and val not in recalled:
                    recalled.append(val)

    if last_role == "tool":
        recalled.append(f"tool_result={last_text.strip()}")

    parts = ["E2E Qwen response"]
    if recalled:
        parts.append("recalled: " + ", ".join(recalled))
    if system_content:
        parts.append("system_ok")
    if last_text:
        parts.append(f"reply_to: {last_text[:60]}")
    return " | ".join(parts)


def _record_and_format_chat(
    messages: List[Dict[str, Any]],
    tokenize: bool = False,
    **kwargs: Any,
) -> Any:
    expected_images, tools = _validate_chat_inputs(messages, **kwargs)
    roles = [str(m.get("role", "")) for m in messages]
    sys_parts = [
        _extract_text(m.get("content"))
        for m in messages
        if str(m.get("role", "")).lower() in ("system", "developer")
    ]
    system_content = "\n".join(p for p in sys_parts if p) or None
    tool_choice = kwargs.get("tool_choice")

    ctx = {
        "messages": copy.deepcopy(messages),
        "tools": copy.deepcopy(tools or []),
        "tool_choice": copy.deepcopy(tool_choice),
        "system_content": system_content,
        "expected_images": expected_images,
    }
    prompt_id = _register_prompt_context(ctx)

    record_ml_event(
        "chat_template_applied",
        roles=roles,
        messages=messages,
        tools_count=len(tools or []),
        system_content=system_content,
        prompt_id=prompt_id,
    )
    if tokenize:
        return [_BOS_MARKER, prompt_id, _EOS_MARKER]
    return f"<|e2e_prompt_id:{prompt_id}|>\n" + json_summary(messages)


def _extract_first_text(text_arg: Any) -> str:
    if isinstance(text_arg, str):
        if not text_arg:
            raise ValueError("text must not be an empty string")
        return text_arg
    if isinstance(text_arg, list):
        if len(text_arg) == 0:
            raise ValueError("text list must not be empty")
        for idx, item in enumerate(text_arg):
            if not isinstance(item, str) or not item:
                raise ValueError(f"text[{idx}] must be a non-empty string")
        return text_arg[0]
    raise TypeError("text must be a non-empty string or non-empty list of strings")


def _validate_images(images: Any, expected_images: int) -> bool:
    if images is None:
        if expected_images > 0:
            raise ValueError(
                f"Prompt contains {expected_images} image placeholder(s) but images=None"
            )
        return False
    img_list = images if isinstance(images, list) else [images]
    if len(img_list) == 0:
        raise ValueError("images must not be an empty list")
    for idx, im in enumerate(img_list):
        size = getattr(im, "size", None)
        if (
            not isinstance(size, tuple)
            or len(size) != 2
            or not isinstance(size[0], (int, float))
            or not isinstance(size[1], (int, float))
            or size[0] <= 0
            or size[1] <= 0
        ):
            raise TypeError(f"images[{idx}] must be an image object with positive (width, height) size")
    if expected_images != len(img_list):
        raise ValueError(
            f"Image count mismatch: prompt expects {expected_images}, got {len(img_list)}"
        )
    return True


def _tokens_to_int_list(tokens: Any) -> List[int]:
    if tokens is None:
        return []
    if hasattr(tokens, "numpy"):
        arr = np.asarray(tokens.numpy())
    elif isinstance(tokens, np.ndarray):
        arr = tokens
    elif isinstance(tokens, (list, tuple)):
        if len(tokens) == 0:
            return []
        arr = np.asarray(tokens)
    else:
        return [int(tokens)]
    if arr.size == 0:
        return []
    return [int(x) for x in arr.reshape(-1).tolist()]


class BitsAndBytesConfig:
    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs


class _FakeConfig:
    def __init__(self, model_type: str) -> None:
        self.model_type = model_type
        self.sampling_rate = 16000


class AutoConfig:
    @staticmethod
    def from_pretrained(pretrained_model_name_or_path: str, **kwargs: Any) -> _FakeConfig:  # noqa: ARG004
        lower = str(pretrained_model_name_or_path).lower()
        if "gemma" in lower:
            mtype = "gemma4" if "4" in lower else "gemma3"
        elif "qwen3.5" in lower or "qwen3_5" in lower or "qwen3.8" in lower:
            mtype = "qwen3_5_vl" if "vl" in lower or "27b" in lower else "qwen3_5"
        elif "qwen3" in lower:
            mtype = "qwen3_vl" if "vl" in lower else "qwen3"
        elif "vl" in lower:
            mtype = "qwen2_5_vl"
        else:
            mtype = "qwen2"
        return _FakeConfig(mtype)


class _FakeParam:
    device = "cuda:0"


class TextIteratorStreamer:
    """Thread-safe queue streamer matching Hugging Face TextIteratorStreamer semantics."""

    def __init__(
        self,
        tokenizer: Any,
        skip_prompt: bool = True,  # noqa: ARG002
        skip_special_tokens: bool = True,  # noqa: ARG002
        timeout: Optional[float] = None,
    ) -> None:
        self.tokenizer = tokenizer
        self.timeout = timeout
        self._queue: queue.Queue[Optional[str]] = queue.Queue()

    def put(self, value: Any) -> None:
        if isinstance(value, str):
            self._queue.put(value)
        elif isinstance(value, (list, tuple)):
            for item in value:
                self._queue.put(str(item))
        else:
            self._queue.put(str(value))

    def end(self) -> None:
        self._queue.put(None)

    def __iter__(self) -> Iterator[str]:
        while True:
            item = self._queue.get(timeout=self.timeout)
            if item is None:
                break
            yield item


class _BatchEncoding(dict):
    def to(self, device: Any) -> "_BatchEncoding":  # noqa: ARG002
        return self


class _FakeTokenizer:
    eos_token_id = 0

    def apply_chat_template(
        self,
        messages: List[Dict[str, Any]],
        tokenize: bool = False,
        add_generation_prompt: bool = True,  # noqa: ARG002
        **kwargs: Any,
    ) -> Any:
        return _record_and_format_chat(messages, tokenize=tokenize, **kwargs)

    def __call__(self, text: Any = None, **kwargs: Any) -> _BatchEncoding:
        raw_text = text if text is not None else kwargs.get("text")
        first_text = _extract_first_text(raw_text)
        m = _PROMPT_ID_RE.search(first_text)
        if m:
            prompt_id = int(m.group(1))
            if _get_prompt_context(prompt_id) is None:
                raise ValueError(f"Unknown or expired prompt_id: {prompt_id}")
            return _BatchEncoding({"input_ids": torch.FakeTensor([[_BOS_MARKER, prompt_id, _EOS_MARKER]])})
        # Untemplated string tokenization (e.g., tts_turkish_server.py VitsModel)
        return _BatchEncoding({"input_ids": torch.FakeTensor([[1, 2, 3, 4]])})

    def decode(self, tokens: Any, skip_special_tokens: bool = True) -> str:  # noqa: ARG002
        tok_list = _tokens_to_int_list(tokens)
        if len(tok_list) == 0:
            return ""
        for idx in range(len(tok_list) - 2):
            if tok_list[idx] == _GEN_START_MARKER and tok_list[idx + 2] == _GEN_END_MARKER:
                gen_id = tok_list[idx + 1]
                text = _get_generated_text(gen_id)
                if text is None:
                    raise ValueError(f"Unknown or expired gen_id in tokens: {gen_id}")
                return text
        return " ".join(f"<tok:{t}>" for t in tok_list)


class _FakeProcessor:
    def __init__(self) -> None:
        self.tokenizer = _FakeTokenizer()

    @classmethod
    def from_pretrained(cls, *args: Any, **kwargs: Any) -> "_FakeProcessor":
        return cls()

    def apply_chat_template(
        self,
        messages: List[Dict[str, Any]],
        tokenize: bool = False,
        add_generation_prompt: bool = True,  # noqa: ARG002
        **kwargs: Any,
    ) -> Any:
        return _record_and_format_chat(messages, tokenize=tokenize, **kwargs)

    def __call__(self, text: Any = None, **kwargs: Any) -> _BatchEncoding:
        raw_text = text if text is not None else kwargs.get("text")
        first_text = _extract_first_text(raw_text)
        images = kwargs.get("images")
        m = _PROMPT_ID_RE.search(first_text)
        if m:
            prompt_id = int(m.group(1))
            ctx = _get_prompt_context(prompt_id)
            if ctx is None:
                raise ValueError(f"Unknown or expired prompt_id: {prompt_id}")
            has_images = _validate_images(images, int(ctx.get("expected_images", 0)))
            row = (
                [_BOS_MARKER, prompt_id, _EOS_MARKER, 1]
                if has_images
                else [_BOS_MARKER, prompt_id, _EOS_MARKER]
            )
            return _BatchEncoding({"input_ids": torch.FakeTensor([row])})

        if images is not None:
            raise ValueError("Processor called with images but without apply_chat_template prompt")
        return _BatchEncoding({"input_ids": torch.FakeTensor([[1, 2, 3, 4]])})


AutoProcessor = _FakeProcessor


class AutoTokenizer:
    @staticmethod
    def from_pretrained(*args: Any, **kwargs: Any) -> _FakeTokenizer:
        return _FakeTokenizer()


class _FakeCausalModel:
    def eval(self) -> "_FakeCausalModel":
        return self

    def parameters(self) -> Iterator[_FakeParam]:
        yield _FakeParam()

    def generate(self, **kwargs: Any) -> torch.FakeTensor:
        fail_mode = os.environ.get("E2E_ML_FAIL_GENERATE", "").strip()
        streamer = kwargs.get("streamer")
        if fail_mode == "oom":
            record_ml_event("qwen_generate_error", mode="oom")
            time.sleep(0.05)
            raise RuntimeError("CUDA out of memory")
        if fail_mode == "midstream" and streamer is not None:
            record_ml_event("qwen_generate_error", mode="midstream")
            streamer.put("partial ")
            time.sleep(0.05)
            raise RuntimeError("CUDA out of memory mid-stream")

        input_ids = kwargs.get("input_ids")
        if input_ids is None:
            raise ValueError("Invalid or untemplated input_ids: apply_chat_template must be called before generate()")
        arr = np.asarray(input_ids.numpy() if hasattr(input_ids, "numpy") else input_ids)
        if arr.ndim != 2 or arr.shape[0] < 1 or arr.shape[1] < 3:
            raise ValueError("Invalid or untemplated input_ids: apply_chat_template must be called before generate()")

        first_row = [int(x) for x in arr[0].tolist()]
        if first_row[0] != _BOS_MARKER or first_row[2] != _EOS_MARKER:
            raise ValueError("Invalid or untemplated input_ids: apply_chat_template must be called before generate()")
        prompt_id = first_row[1]
        ctx = _get_prompt_context(prompt_id)
        if ctx is None:
            raise ValueError(f"Invalid or expired prompt_id {prompt_id} in input_ids")

        reply = _synthesize_response(ctx)
        gen_id = _register_generated_text(reply)

        if streamer is not None:
            words = reply.split(" ")
            for i, w in enumerate(words):
                tok = w if i == 0 else " " + w
                time.sleep(0.005)
                streamer.put(tok)
            streamer.end()
        return torch.FakeTensor([first_row + [_GEN_START_MARKER, gen_id, _GEN_END_MARKER]])


class Qwen2_5_VLForConditionalGeneration:
    @staticmethod
    def from_pretrained(*args: Any, **kwargs: Any) -> _FakeCausalModel:
        record_ml_event("qwen_vl_from_pretrained")
        maybe_load_delay()
        return _FakeCausalModel()


class Qwen2VLForConditionalGeneration(Qwen2_5_VLForConditionalGeneration):
    pass


class Qwen3VLForConditionalGeneration(Qwen2_5_VLForConditionalGeneration):
    pass


class Qwen3_5ForConditionalGeneration(Qwen2_5_VLForConditionalGeneration):
    pass


class Gemma4ForConditionalGeneration(Qwen2_5_VLForConditionalGeneration):
    pass


class AutoModelForImageTextToText(Qwen2_5_VLForConditionalGeneration):
    pass


class AutoModelForVision2Seq(Qwen2_5_VLForConditionalGeneration):
    pass


class AutoModelForMultimodalLM(Qwen2_5_VLForConditionalGeneration):
    pass


class AutoModelForCausalLM:
    @staticmethod
    def from_pretrained(*args: Any, **kwargs: Any) -> _FakeCausalModel:
        record_ml_event("causal_lm_from_pretrained")
        maybe_load_delay()
        return _FakeCausalModel()


class T5EncoderModel:
    @staticmethod
    def from_pretrained(*args: Any, **kwargs: Any) -> Any:
        return SimpleNamespace()


class VitsModel:
    def __init__(self) -> None:
        self.config = SimpleNamespace(sampling_rate=16000)

    @classmethod
    def from_pretrained(cls, *args: Any, **kwargs: Any) -> "VitsModel":
        record_ml_event("vits_from_pretrained")
        return cls()

    def to(self, device: str) -> "VitsModel":  # noqa: ARG002
        return self

    def eval(self) -> "VitsModel":
        return self

    def __call__(self, **kwargs: Any) -> Any:  # noqa: ARG002
        t = np.linspace(0, 0.2, 3200, dtype=np.float32)
        wave = 0.2 * np.sin(2 * np.pi * 440.0 * t)
        return SimpleNamespace(waveform=torch.FakeTensor([wave]))


def json_summary(messages: List[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for msg in messages:
        parts.append(f"{msg.get('role')}:{msg.get('content')}")
    return "\n".join(parts)
