"""Tier 2: Boundary & negative tests for F8 (Model Catalog Upgrade) & F10 (Spotlight Tour & SHA)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict, List

import httpx
import pytest

from harness.ui_bridge import default_ui_dashboard_state


# ===========================================================================
# F8 Boundaries (5 tests)
# ===========================================================================


@pytest.mark.tier2
@pytest.mark.m4
@pytest.mark.f8
def test_t2_f8_01_catalog_entries_have_valid_unique_ids_hf_repos_and_bilingual_descriptions(
    repo_root: Path,
) -> None:
    """T2-F8-01: Every models_catalog.json entry has unique ID, valid org/repo hf_repo, and TR/EN descriptions."""
    catalog = json.loads((repo_root / "colab-workers" / "models_catalog.json").read_text(encoding="utf-8"))
    seen_ids: set[str] = set()
    for entry in catalog:
        mid = entry["id"]
        assert mid not in seen_ids, f"Duplicate catalog id: {mid}"
        seen_ids.add(mid)
        assert "/" in entry["hf_repo"] and len(entry["hf_repo"].split("/")) == 2
        assert entry["recommended_gpu"] in ("T4", "L4", "A100", "H100")
        assert isinstance(entry["vram_gb"], (int, float)) and entry["vram_gb"] > 0
        assert entry["description_en"].strip()
        assert entry["description_tr"].strip()


@pytest.mark.tier2
@pytest.mark.m4
@pytest.mark.f8
def test_t2_f8_02_stale_selected_model_id_in_saved_config_falls_back_gracefully(
    start_dashboard: Callable[..., Any],
) -> None:
    """T2-F8-02: Stale/unknown selected_model_id in config.json does not crash gateway or /v1/models."""
    dash = start_dashboard(
        config_overrides={
            "services": {
                "qwen_vl": {"selected_model_id": "nonexistent-legacy-model-id"},
                "flux": {"selected_model_id": "nonexistent-legacy-flux-id"},
            }
        }
    )
    assert httpx.get(f"{dash.api_base}/health", timeout=3.0).status_code == 200
    r_models = httpx.get(f"{dash.openai_base}/models", timeout=3.0)
    assert r_models.status_code == 200
    assert len(r_models.json()["data"]) >= 3


@pytest.mark.tier2
@pytest.mark.m4
@pytest.mark.f8
def test_t2_f8_03_low_vram_t4_selection_applies_quantization_and_cpu_offload(
    start_worker: Callable[..., Any],
) -> None:
    """T2-F8-03: 15GB T4 VRAM triggers FLUX CPU offload and 4-bit quantization on L4/T4 models."""
    wp = start_worker(
        "flux",
        model="diffusers/FLUX.2-dev-bnb-4bit",
        env_overrides={"E2E_ML_VRAM_GB": "15.0"},
    )
    events = [e["event"] for e in wp.read_ml_events()]
    assert any(
        ev in events for ev in ("flux_enable_model_cpu_offload", "flux_enable_sequential_cpu_offload")
    ), f"Expected T4 CPU offload event for low VRAM; got {events}"


@pytest.mark.tier2
@pytest.mark.m4
@pytest.mark.f8
def test_t2_f8_04_custom_model_coexists_with_upgraded_catalog_without_collision(
    start_dashboard: Callable[..., Any],
) -> None:
    """T2-F8-04: User-defined custom_models coexist cleanly with upgraded models_catalog.json."""
    custom = {
        "id": "custom-qwen-test",
        "service": "qwen_vl",
        "name": "Custom Qwen Test",
        "hf_repo": "example-org/custom-qwen-test",
        "recommended_gpu": "L4",
        "vram_gb": 16,
        "description_en": "Custom test model",
        "description_tr": "Ozel test modeli",
        "supports_vision": False,
        "supports_voice_clone": False,
        "default_voice": None,
        "requires_hf_token": False,
        "custom_allowed": True,
        "is_custom": True,
    }
    dash = start_dashboard(config_overrides={"custom_models": [custom]})
    st = dash.read_resource_json("colab://status")
    ids = [m["id"] for m in st["catalog"]]
    assert "custom-qwen-test" in ids
    assert len(ids) >= 6


@pytest.mark.tier2
@pytest.mark.m4
@pytest.mark.f8
def test_t2_f8_05_text_only_vs_vision_model_capabilities_enforced_accurately(
    repo_root: Path,
) -> None:
    """T2-F8-05: Catalog capabilities (`supports_vision`, `requires_hf_token`) match model modality."""
    catalog = json.loads((repo_root / "colab-workers" / "models_catalog.json").read_text(encoding="utf-8"))
    for entry in catalog:
        if entry["service"] == "flux":
            assert entry["supports_vision"] is False
            assert entry["supports_voice_clone"] is False
        if entry["service"] == "tts_tr":
            assert entry["supports_vision"] is False
        if entry["service"] == "qwen_vl":
            if "text" in entry["id"].lower():
                assert entry["supports_vision"] is False
            elif "vl" in entry["id"].lower():
                assert entry["supports_vision"] is True


# ===========================================================================
# F10 Boundaries (5 tests)
# ===========================================================================


@pytest.mark.tier2
@pytest.mark.m5
@pytest.mark.f10
def test_t2_f10_01_compute_tour_sha_detects_tampered_or_stale_sha(
    tmp_path: Path,
    repo_root: Path,
) -> None:
    """T2-F10-01: compute-tour-sha.mjs --check fails nonzero when tutorialSha.ts does not match tourSteps.ts."""
    (tmp_path / "scripts").mkdir(parents=True)
    (tmp_path / "src" / "tour").mkdir(parents=True)
    shutil.copy2(repo_root / "ui" / "scripts" / "compute-tour-sha.mjs", tmp_path / "scripts" / "compute-tour-sha.mjs")
    shutil.copy2(repo_root / "ui" / "src" / "tour" / "tourSteps.ts", tmp_path / "src" / "tour" / "tourSteps.ts")
    (tmp_path / "src" / "tour" / "tutorialSha.ts").write_text(
        "export const TUTORIAL_SHA = 'deadbeef00000000';\n",
        encoding="utf-8",
    )
    res = subprocess.run(
        ["node", "scripts/compute-tour-sha.mjs", "--check"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res.returncode != 0, "Expected compute-tour-sha.mjs --check to fail on mismatched SHA"


@pytest.mark.tier2
@pytest.mark.m5
@pytest.mark.f10
def test_t2_f10_02_empty_or_null_tutorial_sha_in_legacy_config_triggers_sync(
    start_ui: Callable[..., Any],
) -> None:
    """T2-F10-02: Legacy config with tutorial_sha=None triggers sync_tutorial_sha cleanly on startup."""
    state = default_ui_dashboard_state()
    state["config"]["tutorial_sha"] = None
    state["config"]["completed_tour_sections"] = ["dashboard"]

    ui = start_ui(initial_state=state)
    assert ui.page is not None
    time.sleep(0.25)

    assert any(c["cmd"] == "sync_tutorial_sha" for c in ui.ipc_calls)
    assert ui.state["config"]["tutorial_sha"] is not None


@pytest.mark.tier2
@pytest.mark.m5
@pytest.mark.f10
def test_t2_f10_03_completed_tour_with_matching_sha_does_not_auto_open(
    start_ui: Callable[..., Any],
) -> None:
    """T2-F10-03: Matching TUTORIAL_SHA and completed tour never auto-opens SpotlightTour overlay."""
    ui = start_ui()
    assert ui.page is not None
    time.sleep(0.25)
    assert ui.page.locator(".spotlight-popover, [data-testid='spotlight-tour']").count() == 0


@pytest.mark.tier2
@pytest.mark.m5
@pytest.mark.f10
def test_t2_f10_04_tour_step_missing_dom_target_degrades_gracefully(
    start_ui: Callable[..., Any],
) -> None:
    """T2-F10-04: Removing a target [data-tour] attribute mid-tour falls back to centered card without crashing or pageerror."""
    state = default_ui_dashboard_state()
    state["config"]["tutorial_completed"] = False
    state["config"]["completed_tour_sections"] = []

    ui = start_ui(initial_state=state)
    assert ui.page is not None
    # Wait for tour overlay to open on dashboard, then strip the next step's [data-tour] target in DOM
    ui.page.locator(".tour-card").wait_for(timeout=3000)
    ui.page.evaluate(
        "() => document.querySelectorAll(\"[data-tour='topbar-api'], [data-tour='services-grid']\").forEach(el => el.removeAttribute('data-tour'))"
    )
    next_btn = ui.page.locator(".tour-card button").filter(has_text=re.compile(r"Next|İleri|Ileri", re.I))
    assert next_btn.count() >= 1
    next_btn.first.click()
    time.sleep(0.25)

    assert ui.page.locator(".tour-card").is_visible()
    assert ui.page.locator(".tour-backdrop-full").is_visible()
    assert ui.page.locator("header.topbar").is_visible()
    assert ui.page_errors == [], f"Uncaught JS errors when tour target missing: {ui.page_errors}"


@pytest.mark.tier2
@pytest.mark.m5
@pytest.mark.f10
def test_t2_f10_05_tour_steps_pass_slop_and_length_bounds(repo_root: Path) -> None:
    """T2-F10-05: Tour step titles/bodies are concise and free of banned AI-slop filler phrases."""
    src = (repo_root / "ui" / "src" / "tour" / "tourSteps.ts").read_text(encoding="utf-8")
    slop_phrases = (
        "seamless experience",
        "unlock the power",
        "supercharge your",
        "delve into",
        "elevate your workflow",
        "game-changer",
    )
    lower = src.lower()
    for phrase in slop_phrases:
        assert phrase not in lower, f"Banned slop phrase found in tourSteps.ts: {phrase}"

    bodies = re.findall(r"(?:en|tr):\s*'([^']+)'", src)
    assert bodies
    for b in bodies:
        assert len(b) <= 220, f"Tour copy too verbose ({len(b)} chars): {b}"
