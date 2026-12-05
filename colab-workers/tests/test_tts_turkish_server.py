import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

import tts_turkish_server as tts


def test_health_and_503_500_contracts():
    mgr = tts.TurkishTTSManager(default_model="coqui-xtts-v2-tr")
    tts.manager = mgr
    client = TestClient(tts.app)

    h1 = client.get("/health")
    assert h1.status_code == 200
    b1 = h1.json()
    assert b1["status"] == "loading"
    assert b1["service"] == "tts_tr"
    assert b1["model"] == "coqui-xtts-v2-tr"
    assert b1["loaded"] is False
    assert b1["stage"] == "starting"

    r503 = client.post("/v1/audio/speech", json={"input": "Merhaba"})
    assert r503.status_code == 503
    assert r503.json() == {
        "error": {"message": "Model still loading...", "type": "service_unavailable"}
    }

    mgr._set_progress("error", None, "boom", error="boom")
    r500 = client.post("/v1/audio/speech", json={"input": "Merhaba"})
    assert r500.status_code == 500
    assert r500.json()["error"]["type"] == "server_error"


def test_voices_endpoint_schema_matches_contract():
    mgr = tts.TurkishTTSManager(default_model="coqui-xtts-v2-tr")
    tts.manager = mgr
    client = TestClient(tts.app)

    resp = client.get("/v1/voices")
    assert resp.status_code == 200
    body = resp.json()
    assert body["model_id"] == "coqui-xtts-v2-tr"
    assert body["default_voice"] == "Claribel Dervla"
    assert isinstance(body["voices"], list)
    assert len(body["voices"]) == len(tts.CATALOG_MODELS)
    for item in body["voices"]:
        assert "model_id" in item
        assert "name" in item
        assert "default_voice" in item
        assert isinstance(item["voices"], list)


def test_xtts_speaker_mapping_accepts_default_tr():
    recorded = {}

    class FakeXTTS:
        def tts(self, **kwargs):
            recorded.update(kwargs)
            return [0.0, 0.1, -0.1]

    mgr = tts.TurkishTTSManager(default_model="coqui-xtts-v2-tr")
    mgr.active_engine = "xtts_v2"
    mgr.engine_obj = FakeXTTS()
    mgr.loaded = True
    mgr._set_progress("ready", 100.0, "ready")

    for voice in ("default", "default_tr", "alloy"):
        recorded.clear()
        wav_bytes, ctype = mgr.synthesize(
            tts.SpeechRequest(model="coqui-xtts-v2-tr", input="Merhaba", voice=voice)
        )
        assert ctype == "audio/wav"
        assert wav_bytes.startswith(b"RIFF")
        assert recorded["speaker"] == "Claribel Dervla"


def test_piper_uses_synthesize_wav():
    called = {"count": 0}

    class FakePiper:
        def synthesize_wav(self, text, wf):
            called["count"] += 1
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(22050)
            wf.writeframes(b"\x00\x00" * 10)

    mgr = tts.TurkishTTSManager(default_model="piper-tr-dfki")
    mgr.active_engine = "piper_tr"
    mgr.engine_obj = FakePiper()
    mgr.loaded = True
    mgr._set_progress("ready", 100.0, "ready")

    wav_bytes, ctype = mgr.synthesize(
        tts.SpeechRequest(model="piper-tr-dfki", input="Merhaba")
    )
    assert called["count"] == 1
    assert ctype == "audio/wav"
    assert wav_bytes.startswith(b"RIFF")


def test_configure_cache_dirs_sets_hf_and_tts_home(tmp_path, monkeypatch):
    monkeypatch.delenv("HF_HOME", raising=False)
    monkeypatch.delenv("TTS_HOME", raising=False)
    cache_dir = str(tmp_path / "hf_cache")
    tts.configure_cache_dirs(cache_dir)
    assert os.environ["HF_HOME"] == cache_dir
    assert os.environ["TTS_HOME"] == os.path.join(cache_dir, "tts")
    assert os.path.isdir(os.environ["TTS_HOME"])


def test_ensure_engine_package_installs_missing_and_raises_on_failure(monkeypatch):
    calls = []
    monkeypatch.setattr(tts.importlib.util, "find_spec", lambda name: None)

    def fake_run_ok(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(tts.subprocess, "run", fake_run_ok)
    tts._ensure_engine_package("xtts_v2")
    tts._ensure_engine_package("chatterbox")
    tts._ensure_engine_package("f5_tts_tr")
    tts._ensure_engine_package("piper_tr")
    assert [c[-1] for c in calls] == [
        "coqui-tts",
        "chatterbox-tts",
        "f5-tts",
        "piper-tts",
    ]
    assert all(c[0] == sys.executable for c in calls)

    def fake_run_fail(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="pip error")

    monkeypatch.setattr(tts.subprocess, "run", fake_run_fail)
    with pytest.raises(RuntimeError, match="pip error"):
        tts._ensure_engine_package("xtts_v2")


def test_background_load_failure_surfaces_error_on_health(monkeypatch):
    mgr = tts.TurkishTTSManager(default_model="coqui-xtts-v2-tr")
    monkeypatch.setattr(tts, "_ensure_engine_package", lambda eng: (_ for _ in ()).throw(RuntimeError("install boom")))
    t = mgr.start_background_load()
    t.join(timeout=2.0)
    assert not t.is_alive()
    h = mgr.get_health()
    assert h["status"] == "error"
    assert h["loaded"] is False
    assert h["stage"] == "error"
    assert "install boom" in h["error"]


def test_health_resources_cuda_mem_get_info_nvidia_smi_and_cpu_fallback(monkeypatch):
    import torch

    # 1. GPU telemetry via torch.cuda.mem_get_info + get_device_name
    torch.cuda._available = True
    monkeypatch.setattr(torch.cuda, "get_device_name", lambda idx=0: "NVIDIA L4", raising=False)
    monkeypatch.setattr(
        torch.cuda,
        "mem_get_info",
        lambda idx=0: (int(20.0 * (1024**3)), int(24.0 * (1024**3))),
        raising=False,
    )
    try:
        mgr = tts.TurkishTTSManager(default_model="coqui-xtts-v2-tr")
        tts.manager = mgr
        client = TestClient(tts.app)
        res = client.get("/health").json()["resources"]
        assert res["gpu_name"] == "NVIDIA L4"
        assert res["gpu_model"] == "NVIDIA L4"
        assert res["vram_total_mb"] == 24576.0
        assert res["vram_used_mb"] == 4096.0
        assert res["ram_total_mb"] > 0
        assert res["disk_total_gb"] > 0
        assert res["cpu_cores"] >= 1
    finally:
        torch.cuda._available = False

    # 2. CPU-only with nvidia-smi fallback returning GPU telemetry
    monkeypatch.setattr(
        tts.subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(
            a[0], 0, stdout="Tesla T4, 1024, 15360\n", stderr=""
        ),
    )
    res_smi = tts.collect_system_resources()
    assert res_smi["gpu_model"] == "Tesla T4"
    assert res_smi["vram_used_mb"] == 1024.0
    assert res_smi["vram_total_mb"] == 15360.0

    # 3. CPU-only with failing nvidia-smi returns RAM, disk, and CPU cores
    monkeypatch.setattr(
        tts.subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(a[0], 1, stdout="", stderr="no gpu"),
    )
    res_cpu = tts.collect_system_resources()
    assert res_cpu["gpu_name"] is None
    assert res_cpu["vram_total_mb"] is None
    assert res_cpu["ram_total_mb"] > 0
    assert res_cpu["disk_total_gb"] > 0
    assert res_cpu["cpu_cores"] >= 1


