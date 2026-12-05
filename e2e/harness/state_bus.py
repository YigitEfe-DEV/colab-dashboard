"""Atomic JSON state and JSONL invocation audit log shared between tests and PATH shims."""

from __future__ import annotations

import copy
import fcntl
import json
import os
import re
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional


DEFAULT_SHIM_STATE: Dict[str, Any] = {
    "version": "0.8.0",
    "usage": {
        "balance_cu": 100.0,
        "usage_rate_per_hour": 0.0,
        "active_assignments": 0,
    },
    "usage_sequence": [],
    "usage_fail": None,
    "sessions": [],
    "sessions_by_config": {},
    "drivemount": {
        "mode": "success",
        "auth_url": "https://accounts.google.com/o/oauth2/auth?mock=drive",
        "auth_delay_s": 0.0,
    },
    "ismount_drive": False,
    "drive_cache_dir": None,
    "tunnel": {
        "mode": "forward",
        "target_host": "127.0.0.1",
        "target_port": 0,
        "drop_after_ms": 0,
        "drop_once": False,
    },
    "tunnels_by_local_port": {},
    "nvidia_smi": {},
    "ssh_behavior": {
        "hang_seconds": 0.0,
        "spawn_sleep_child": False,
        "fail_subcommands": [],
        "fail_counts": {},
        "hang_subcommands": [],
        "hang_counts": {},
        "exec_launch_ok": True,
    },
    "stop_404_sessions": [],
    "uploaded_files": [],
    "remote_pids": {},
}


@contextmanager
def _state_lock(state_file: Path) -> Iterator[None]:
    lock_path = state_file.with_suffix(state_file.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


class ShimStateBus:
    """Thread- and process-safe state + audit log controller for E2E shims."""

    def __init__(self, state_file: Path, log_file: Path) -> None:
        self.state_file = Path(state_file)
        self.log_file = Path(log_file)

    def init(self, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        state = copy.deepcopy(DEFAULT_SHIM_STATE)
        if overrides:
            _deep_merge(state, overrides)
        self.write_state(state)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        if not self.log_file.exists():
            self.log_file.write_text("", encoding="utf-8")
        return state

    def read_state(self) -> Dict[str, Any]:
        with _state_lock(self.state_file):
            if not self.state_file.exists():
                return copy.deepcopy(DEFAULT_SHIM_STATE)
            raw = self.state_file.read_text(encoding="utf-8")
            if not raw.strip():
                return copy.deepcopy(DEFAULT_SHIM_STATE)
            return json.loads(raw)

    def write_state(self, state: Dict[str, Any]) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        with _state_lock(self.state_file):
            fd, tmp_name = tempfile.mkstemp(
                prefix=".shim_state_",
                suffix=".tmp",
                dir=str(self.state_file.parent),
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(state, f, indent=2, sort_keys=True)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp_name, self.state_file)
            finally:
                if os.path.exists(tmp_name):
                    try:
                        os.unlink(tmp_name)
                    except OSError:
                        pass

    def update(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        with _state_lock(self.state_file):
            if self.state_file.exists() and self.state_file.read_text(encoding="utf-8").strip():
                state = json.loads(self.state_file.read_text(encoding="utf-8"))
            else:
                state = copy.deepcopy(DEFAULT_SHIM_STATE)
            _deep_merge(state, patch)
            fd, tmp_name = tempfile.mkstemp(
                prefix=".shim_state_",
                suffix=".tmp",
                dir=str(self.state_file.parent),
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(state, f, indent=2, sort_keys=True)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp_name, self.state_file)
            finally:
                if os.path.exists(tmp_name):
                    try:
                        os.unlink(tmp_name)
                    except OSError:
                        pass
            return state

    def set_tunnel_target(
        self,
        local_port: int,
        target_port: int,
        mode: str = "forward",
        drop_after_ms: int = 0,
        drop_once: bool = False,
    ) -> None:
        self.update(
            {
                "tunnels_by_local_port": {
                    str(local_port): {
                        "mode": mode,
                        "target_host": "127.0.0.1",
                        "target_port": target_port,
                        "drop_after_ms": drop_after_ms,
                        "drop_once": drop_once,
                    }
                }
            }
        )

    def append_log(self, entry: Dict[str, Any]) -> None:
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        record = dict(entry)
        record.setdefault("ts", time.time())
        line = json.dumps(record, ensure_ascii=False) + "\n"
        with _state_lock(self.log_file):
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(line)
                f.flush()

    def read_logs(self) -> List[Dict[str, Any]]:
        if not self.log_file.exists():
            return []
        out: List[Dict[str, Any]] = []
        with _state_lock(self.log_file):
            for raw in self.log_file.read_text(encoding="utf-8").splitlines():
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    out.append(json.loads(raw))
                except json.JSONDecodeError:
                    continue
        return out

    def clear_logs(self) -> None:
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        with _state_lock(self.log_file):
            self.log_file.write_text("", encoding="utf-8")


def _deep_merge(dst: Dict[str, Any], src: Dict[str, Any]) -> None:
    for key, val in src.items():
        if isinstance(val, dict) and isinstance(dst.get(key), dict):
            _deep_merge(dst[key], val)
        else:
            dst[key] = copy.deepcopy(val)


def find_worker_launch_calls(
    calls: List[Dict[str, Any]],
    script_name: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return `colab ssh` or `colab exec` audit entries that launch a worker script.

    Inspects `effective_cmd`, `remote_cmd`, and `stdin` and requires an actual Python
    or `start_new_session` launch invocation so `pkill`/`echo` commands never match.
    """
    target_pat = re.escape(script_name) if script_name else r"[A-Za-z0-9_]+_server\.py"
    launch_re = re.compile(rf"\bpython(?:3(?:\.\d+)?)?\s+[^\n;|&]*{target_pat}\b")
    target_re = re.compile(target_pat)
    matches: List[Dict[str, Any]] = []
    for c in calls:
        if c.get("tool") != "colab":
            continue
        subcmd = c.get("subcmd")
        if subcmd not in ("ssh", "exec"):
            continue
        argv_str = " ".join(c.get("argv") or [])
        if "--proxy-mode" in argv_str:
            continue
        cmd_text = "\n".join(
            part
            for part in (
                c.get("effective_cmd") or "",
                c.get("remote_cmd") or "",
                c.get("stdin") or "",
            )
            if part
        )
        unescaped = cmd_text.replace("'\\''", "'")
        is_launch = bool(
            launch_re.search(unescaped)
            or ("start_new_session" in unescaped and target_re.search(unescaped))
        )
        if is_launch:
            matches.append(c)
    return matches


def effective_launch_command(call: Dict[str, Any]) -> str:
    """Extract the unescaped effective shell/script text from a worker launch call."""
    eff = str(call.get("effective_cmd") or "")
    remote = str(call.get("remote_cmd") or "")
    stdin_txt = str(call.get("stdin") or "")
    if eff:
        if stdin_txt.strip() and stdin_txt.strip() not in eff:
            raw = f"{eff}\n{stdin_txt}"
        else:
            raw = eff
    elif remote and stdin_txt.strip():
        raw = f"{remote}\n{stdin_txt}"
    else:
        raw = remote or stdin_txt
    return raw.replace("'\\''", "'")
