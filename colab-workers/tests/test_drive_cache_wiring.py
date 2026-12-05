import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest
import torch

import flux_server as flux
import qwen_vl_server as qvl
import tts_turkish_server as tts

WORKERS_DIR = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "module_name,recorded_libs",
    [
        ("qwen_vl_server", ["huggingface_hub", "transformers"]),
        ("flux_server", ["huggingface_hub", "transformers", "diffusers"]),
        ("tts_turkish_server", []),
    ],
)
def test_workers_configure_cache_env_before_hf_library_imports(
    tmp_path, module_name, recorded_libs
):
    """Subprocess test verifying --cache-dir sets HF_* env vars BEFORE importing HF/diffusers."""
    fake_site = tmp_path / "fake_site"
    fake_site.mkdir()
    snapshot_file = tmp_path / "import_snapshots.json"
    cache_dir = tmp_path / "drive_cache"

    # Fake minimal dependencies that record os.environ at exact import time
    (fake_site / "torch.py").write_text(
        "class _Cuda:\n"
        "    @staticmethod\n"
        "    def is_available(): return False\n"
        "    @staticmethod\n"
        "    def is_bf16_supported(): return False\n"
        "cuda = _Cuda\n"
        "bfloat16 = 'bf16'\nfloat16 = 'fp16'\nfloat32 = 'fp32'\n"
        "class Generator:\n"
        "    def __init__(self, device='cpu'): pass\n"
        "    def manual_seed(self, s): return self\n"
        "inference_mode = lambda: None\n"
    )
    (fake_site / "uvicorn.py").write_text("run = lambda *a, **kw: None\n")
    (fake_site / "numpy.py").write_text(
        "ndarray = list\nfloat32 = 'float32'\nint16 = 'int16'\n"
    )

    recorder_helper = (
        "import json, os\n"
        f"snap_path = {repr(str(snapshot_file))}\n"
        "def record(lib):\n"
        "    data = json.loads(open(snap_path).read()) if os.path.exists(snap_path) else {}\n"
        "    data[lib] = {\n"
        "        'HF_HOME': os.environ.get('HF_HOME'),\n"
        "        'HF_HUB_CACHE': os.environ.get('HF_HUB_CACHE'),\n"
        "        'HUGGINGFACE_HUB_CACHE': os.environ.get('HUGGINGFACE_HUB_CACHE'),\n"
        "        'TRANSFORMERS_CACHE': os.environ.get('TRANSFORMERS_CACHE'),\n"
        "        'TTS_HOME': os.environ.get('TTS_HOME'),\n"
        "    }\n"
        "    with open(snap_path, 'w') as f: json.dump(data, f)\n"
    )
    (fake_site / "_rec.py").write_text(recorder_helper)
    (fake_site / "huggingface_hub.py").write_text(
        "import _rec; _rec.record('huggingface_hub')\n"
        "snapshot_download = lambda **kw: '/tmp/fake'\n"
        "hf_hub_download = lambda **kw: '/tmp/fake'\n"
    )
    (fake_site / "transformers.py").write_text(
        "import _rec; _rec.record('transformers')\n"
        "class _D:\n"
        "    @classmethod\n"
        "    def from_pretrained(cls, *a, **kw): return cls()\n"
        "AutoConfig = AutoModelForCausalLM = AutoProcessor = AutoTokenizer = _D\n"
        "BitsAndBytesConfig = TextIteratorStreamer = _D\n"
        "Qwen2_5_VLForConditionalGeneration = T5EncoderModel = VitsModel = _D\n"
    )
    (fake_site / "diffusers.py").write_text(
        "import _rec; _rec.record('diffusers')\n"
        "class _D:\n"
        "    @classmethod\n"
        "    def from_pretrained(cls, *a, **kw): return cls()\n"
        "BitsAndBytesConfig = FluxPipeline = FluxTransformer2DModel = _D\n"
    )

    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in (
            "HF_HOME",
            "HF_HUB_CACHE",
            "HUGGINGFACE_HUB_CACHE",
            "TRANSFORMERS_CACHE",
            "TTS_HOME",
        )
    }
    env["PYTHONPATH"] = f"{fake_site}:{WORKERS_DIR}"

    code = (
        f"import json, os, sys; "
        f"sys.argv = ['{module_name}.py', '--cache-dir', {repr(str(cache_dir))}]; "
        f"import {module_name}; "
        f"print(json.dumps({{"
        f"'HF_HOME': os.environ.get('HF_HOME'), "
        f"'HF_HUB_CACHE': os.environ.get('HF_HUB_CACHE'), "
        f"'HUGGINGFACE_HUB_CACHE': os.environ.get('HUGGINGFACE_HUB_CACHE'), "
        f"'TRANSFORMERS_CACHE': os.environ.get('TRANSFORMERS_CACHE'), "
        f"'TTS_HOME': os.environ.get('TTS_HOME')"
        f"}}))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    final_env = json.loads(proc.stdout.strip().splitlines()[-1])
    expected_hub = str(cache_dir / "hub")
    assert final_env["HF_HOME"] == str(cache_dir)
    assert final_env["HF_HUB_CACHE"] == expected_hub
    assert final_env["HUGGINGFACE_HUB_CACHE"] == expected_hub
    assert final_env["TRANSFORMERS_CACHE"] == expected_hub
    if module_name == "tts_turkish_server":
        assert final_env["TTS_HOME"] == str(cache_dir / "tts")

    if recorded_libs:
        snaps = json.loads(snapshot_file.read_text())
        for lib in recorded_libs:
            assert snaps[lib]["HF_HOME"] == str(cache_dir)
            assert snaps[lib]["HF_HUB_CACHE"] == expected_hub
            assert snaps[lib]["HUGGINGFACE_HUB_CACHE"] == expected_hub
            assert snaps[lib]["TRANSFORMERS_CACHE"] == expected_hub


def test_qwen_vl_cold_download_then_warm_cache_reuse(tmp_path, monkeypatch):
    cache_root = tmp_path / "drive_qwen"
    expected_hub = str(cache_root / "hub")
    downloads = []
    recorded_cache_dirs = []

    def fake_snapshot_download(**kwargs):
        cache_dir = kwargs.get("cache_dir")
        recorded_cache_dirs.append(("snapshot_download", cache_dir))
        repo_dir = Path(cache_dir) / f"models--{kwargs['repo_id'].replace('/', '--')}"
        marker = repo_dir / "snapshots" / "main" / "weights.safetensors"
        if not marker.exists():
            downloads.append(kwargs["repo_id"])
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_bytes(b"weights")
        return str(marker.parent)

    class FakeTok:
        tokenizer = types.SimpleNamespace(eos_token_id=2)

    monkeypatch.setattr(qvl, "snapshot_download", fake_snapshot_download)
    monkeypatch.setattr(
        qvl.AutoConfig,
        "from_pretrained",
        lambda path, **kw: (
            recorded_cache_dirs.append(("AutoConfig", kw.get("cache_dir")))
            or types.SimpleNamespace(model_type="qwen2_5_vl")
        ),
    )
    monkeypatch.setattr(
        qvl.AutoProcessor,
        "from_pretrained",
        lambda path, **kw: (
            recorded_cache_dirs.append(("AutoProcessor", kw.get("cache_dir"))) or FakeTok()
        ),
    )
    monkeypatch.setattr(
        qvl.Qwen2_5_VLForConditionalGeneration,
        "from_pretrained",
        lambda path, **kw: (
            recorded_cache_dirs.append(("Qwen2_5_VL", kw.get("cache_dir")))
            or types.SimpleNamespace(eval=lambda: None)
        ),
    )

    # Cold start populates Drive cache
    rt1 = qvl.ModelRuntime(model_repo="org/qwen-vl", quantize="none", cache_dir=str(cache_root))
    rt1.load()
    assert rt1.loaded is True
    assert downloads == ["org/qwen-vl"]
    assert all(cd == expected_hub for _, cd in recorded_cache_dirs)

    # Warm start (new session / new ModelRuntime) reuses cached snapshot without downloading again
    recorded_cache_dirs.clear()
    rt2 = qvl.ModelRuntime(model_repo="org/qwen-vl", quantize="none", cache_dir=str(cache_root))
    rt2.load()
    assert rt2.loaded is True
    assert downloads == ["org/qwen-vl"]
    assert all(cd == expected_hub for _, cd in recorded_cache_dirs)


def test_flux_cold_download_then_warm_cache_reuse(tmp_path, monkeypatch):
    cache_root = tmp_path / "drive_flux"
    expected_hub = str(cache_root / "hub")
    downloads = []
    recorded_cache_dirs = []

    def fake_snapshot_download(**kwargs):
        cache_dir = kwargs.get("cache_dir")
        recorded_cache_dirs.append(("snapshot_download", cache_dir))
        repo_dir = Path(cache_dir) / f"models--{kwargs['repo_id'].replace('/', '--')}"
        marker = repo_dir / "snapshots" / "main" / "flux.safetensors"
        if not marker.exists():
            downloads.append(kwargs["repo_id"])
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_bytes(b"flux-weights")
        return str(marker.parent)

    class FakePipe:
        safety_checker = "x"
        requires_safety_checker = True

        def enable_vae_slicing(self):
            pass

        def load_lora_weights(self, repo, **kw):
            recorded_cache_dirs.append(("load_lora_weights", kw.get("cache_dir")))

    monkeypatch.setattr(flux, "snapshot_download", fake_snapshot_download)
    monkeypatch.setattr(
        flux.FluxPipeline,
        "from_pretrained",
        lambda path, **kw: (
            recorded_cache_dirs.append(("FluxPipeline", kw.get("cache_dir"))) or FakePipe()
        ),
    )

    torch.cuda._available = False
    rt1 = flux.FluxRuntime(
        model_repo="diffusers/FLUX.1-dev-bnb-4bit",
        quantize="none",
        default_lora="user/my-lora",
        cache_dir=str(cache_root),
    )
    rt1.load()
    assert rt1.loaded is True
    assert downloads == ["diffusers/FLUX.1-dev-bnb-4bit"]
    assert ("snapshot_download", expected_hub) in recorded_cache_dirs
    assert ("FluxPipeline", expected_hub) in recorded_cache_dirs
    assert ("load_lora_weights", expected_hub) in recorded_cache_dirs

    recorded_cache_dirs.clear()
    rt2 = flux.FluxRuntime(
        model_repo="diffusers/FLUX.1-dev-bnb-4bit",
        quantize="none",
        default_lora="user/my-lora",
        cache_dir=str(cache_root),
    )
    rt2.load()
    assert rt2.loaded is True
    assert downloads == ["diffusers/FLUX.1-dev-bnb-4bit"]
    assert all(cd == expected_hub for _, cd in recorded_cache_dirs)


def test_tts_cold_download_then_warm_cache_reuse(tmp_path, monkeypatch):
    cache_root = tmp_path / "drive_tts"
    expected_hub = str(cache_root / "hub")
    downloads = []
    recorded_cache_dirs = []

    monkeypatch.delenv("HF_HOME", raising=False)
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    monkeypatch.delenv("TRANSFORMERS_CACHE", raising=False)
    monkeypatch.delenv("TTS_HOME", raising=False)

    fake_hf = types.ModuleType("huggingface_hub")

    def fake_snapshot_download(**kwargs):
        cache_dir = kwargs.get("cache_dir")
        recorded_cache_dirs.append(("snapshot_download", cache_dir))
        marker = Path(cache_dir) / "mms" / "model.safetensors"
        if not marker.exists():
            downloads.append(kwargs["repo_id"])
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_bytes(b"vits")
        return str(marker.parent)

    def fake_hf_hub_download(**kwargs):
        cache_dir = kwargs.get("cache_dir")
        recorded_cache_dirs.append(("hf_hub_download", cache_dir))
        fpath = Path(cache_dir) / kwargs["filename"].replace("/", "_")
        if not fpath.exists():
            downloads.append(kwargs["filename"])
            fpath.parent.mkdir(parents=True, exist_ok=True)
            fpath.write_bytes(b"onnx")
        return str(fpath)

    fake_hf.snapshot_download = fake_snapshot_download
    fake_hf.hf_hub_download = fake_hf_hub_download
    monkeypatch.setitem(sys.modules, "huggingface_hub", fake_hf)

    fake_tr = types.ModuleType("transformers")

    class FakeAutoTok:
        @classmethod
        def from_pretrained(cls, path, **kw):
            recorded_cache_dirs.append(("AutoTokenizer", kw.get("cache_dir")))
            return cls()

    class FakeVits:
        @classmethod
        def from_pretrained(cls, path, **kw):
            recorded_cache_dirs.append(("VitsModel", kw.get("cache_dir")))
            return cls()

        def to(self, dev):
            return self

        def eval(self):
            return self

    fake_tr.AutoTokenizer = FakeAutoTok
    fake_tr.VitsModel = FakeVits
    monkeypatch.setitem(sys.modules, "transformers", fake_tr)

    # Cold load mms_tur
    mgr1 = tts.TurkishTTSManager(
        default_model="mms-tts-tur",
        lazy_mode=True,
        cache_dir=str(cache_root),
    )
    mgr1._load_engine_unlocked("mms_tur")
    assert os.environ["HF_HOME"] == str(cache_root)
    assert os.environ["HF_HUB_CACHE"] == expected_hub
    assert os.environ["TTS_HOME"] == str(cache_root / "tts")
    assert downloads == ["facebook/mms-tts-tur"]
    assert all(cd == expected_hub for _, cd in recorded_cache_dirs)

    # Warm load mms_tur in fresh manager reuses cache without re-downloading
    recorded_cache_dirs.clear()
    mgr2 = tts.TurkishTTSManager(
        default_model="mms-tts-tur",
        lazy_mode=True,
        cache_dir=str(cache_root),
    )
    mgr2._load_engine_unlocked("mms_tur")
    assert downloads == ["facebook/mms-tts-tur"]
    assert all(cd == expected_hub for _, cd in recorded_cache_dirs)

    # Also verify piper_tr passes explicit cache_dir to hf_hub_download
    fake_piper = types.ModuleType("piper")
    fake_piper.PiperVoice = types.SimpleNamespace(load=lambda p: "piper-voice")
    monkeypatch.setitem(sys.modules, "piper", fake_piper)
    monkeypatch.setattr(tts, "_ensure_engine_package", lambda eng: None)
    recorded_cache_dirs.clear()
    mgr2._load_engine_unlocked("piper_tr")
    assert all(cd == expected_hub for _, cd in recorded_cache_dirs)


def test_tts_cache_dir_overrides_stale_tts_home_at_import_and_xtts_load(tmp_path, monkeypatch):
    """--cache-dir must override pre-existing stale TTS_HOME both at import time and xtts_v2 load."""
    fake_site = tmp_path / "fake_site_tts"
    fake_site.mkdir()
    cache_dir = tmp_path / "drive_tts_override"
    stale_tts_home = str(tmp_path / "wrong_tts")
    expected_tts_home = os.path.join(str(cache_dir), "tts")

    (fake_site / "torch.py").write_text(
        "class _Cuda:\n"
        "    @staticmethod\n"
        "    def is_available(): return False\n"
        "cuda = _Cuda\n"
    )
    (fake_site / "uvicorn.py").write_text("run = lambda *a, **kw: None\n")
    (fake_site / "numpy.py").write_text(
        "ndarray = list\nfloat32 = 'float32'\nint16 = 'int16'\n"
    )

    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in (
            "HF_HOME",
            "HF_HUB_CACHE",
            "HUGGINGFACE_HUB_CACHE",
            "TRANSFORMERS_CACHE",
        )
    }
    env["TTS_HOME"] = stale_tts_home
    env["PYTHONPATH"] = f"{fake_site}:{WORKERS_DIR}"

    code = (
        "import json, os, sys; "
        f"sys.argv = ['tts_turkish_server.py', '--cache-dir', {repr(str(cache_dir))}]; "
        "import tts_turkish_server; "
        "print(json.dumps({"
        "'HF_HOME': os.environ.get('HF_HOME'), "
        "'TTS_HOME': os.environ.get('TTS_HOME')"
        "}))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    import_env = json.loads(proc.stdout.strip().splitlines()[-1])
    assert import_env["HF_HOME"] == str(cache_dir)
    assert import_env["TTS_HOME"] == expected_tts_home

    # Omitting --cache-dir and HF_HOME preserves existing TTS_HOME
    no_cache_code = (
        "import json, os, sys; "
        "sys.argv = ['tts_turkish_server.py']; "
        "import tts_turkish_server; "
        "print(json.dumps({'TTS_HOME': os.environ.get('TTS_HOME')}))"
    )
    proc_no_cache = subprocess.run(
        [sys.executable, "-c", no_cache_code],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    no_cache_env = json.loads(proc_no_cache.stdout.strip().splitlines()[-1])
    assert no_cache_env["TTS_HOME"] == stale_tts_home

    # Runtime xtts_v2 load with stale TTS_HOME in os.environ also overrides to <cache_dir>/tts
    recorded_xtts_env = {}

    class FakeTTS:
        def __init__(self, model_name):
            recorded_xtts_env["model_name"] = model_name
            recorded_xtts_env["TTS_HOME"] = os.environ.get("TTS_HOME")
            recorded_xtts_env["HF_HOME"] = os.environ.get("HF_HOME")

        def to(self, dev):
            return self

    fake_tts_pkg = types.ModuleType("TTS")
    fake_tts_api = types.ModuleType("TTS.api")
    fake_tts_api.TTS = FakeTTS
    fake_tts_pkg.api = fake_tts_api
    monkeypatch.setitem(sys.modules, "TTS", fake_tts_pkg)
    monkeypatch.setitem(sys.modules, "TTS.api", fake_tts_api)
    monkeypatch.setattr(tts, "_ensure_engine_package", lambda eng: None)
    monkeypatch.setenv("TTS_HOME", stale_tts_home)

    mgr = tts.TurkishTTSManager(
        default_model="coqui-xtts-v2-tr",
        lazy_mode=True,
        cache_dir=str(cache_dir),
    )
    mgr._load_engine_unlocked("xtts_v2")
    assert os.environ["TTS_HOME"] == expected_tts_home
    assert recorded_xtts_env["TTS_HOME"] == expected_tts_home
    assert recorded_xtts_env["HF_HOME"] == str(cache_dir)
