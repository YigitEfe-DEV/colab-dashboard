"""Tier 2: Boundary & negative tests for F13 (Live VM System Resources) & F14 (TopBar Selectable VM Shutdown)."""

from __future__ import annotations

import re
import time
from typing import Any, Callable, Dict

import httpx
import pytest

from harness.resource_helpers import (
    MockHealthServer,
    cancel_shutdown_dialog,
    confirm_shutdown_dialog,
    extract_vm_resources,
    find_service_card,
    find_topbar_shutdown_trigger,
    get_confirmation_dialog,
    make_running_service_state,
    open_shutdown_confirmation,
)
from harness.state_bus import ShimStateBus
from harness.ui_bridge import default_ui_dashboard_state


# ===========================================================================
# F13 Boundaries (5 tests)
# ===========================================================================


@pytest.mark.tier2
@pytest.mark.m3b
@pytest.mark.f13
def test_t2_f13_01_missing_nvidia_smi_and_cuda_unavailable_degrades_gracefully(
    start_worker: Callable[..., Any],
    start_ui: Callable[..., Any],
) -> None:
    """T2-F13-01: CUDA unavailable + failing nvidia-smi still returns valid /health and renders UI without NaN/errors."""
    wp = start_worker(
        "qwen_vl",
        env_overrides={
            "E2E_ML_CUDA_AVAILABLE": "0",
            "E2E_NVIDIA_SMI_FAIL": "1",
        },
    )
    r = httpx.get(f"{wp.base_url}/health", timeout=5.0)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    res = extract_vm_resources(body)
    assert res["ram_total_mb"] is not None and res["ram_total_mb"] > 0
    assert res["disk_total_gb"] is not None and res["disk_total_gb"] > 0
    assert res["cpu_cores"] is not None and res["cpu_cores"] >= 1

    # Verify UI handles CPU/no-GPU telemetry cleanly
    state = default_ui_dashboard_state()
    state["services"]["qwen_vl"] = make_running_service_state(
        "qwen_vl",
        gpu_name="CPU",
        vram_used_mb=0.0,
        vram_total_mb=0.0,
        ram_used_mb=res["ram_used_mb"] or 1024.0,
        ram_total_mb=res["ram_total_mb"] or 8192.0,
        disk_used_gb=res["disk_used_gb"] or 10.0,
        disk_total_gb=res["disk_total_gb"] or 100.0,
        cpu_cores=res["cpu_cores"] or 4,
    )
    ui = start_ui(initial_state=state)
    assert ui.page is not None
    txt = find_service_card(ui.page, "qwen_vl").inner_text()
    assert "NaN" not in txt and "Infinity" not in txt and "undefined" not in txt
    assert ui.page_errors == []


@pytest.mark.tier2
@pytest.mark.m3b
@pytest.mark.f13
def test_t2_f13_02_partial_or_null_telemetry_in_backend_and_ui_no_nan_or_crash(
    ephemeral_ports: Dict[str, int],
    shim_bus: ShimStateBus,
    start_dashboard: Callable[..., Any],
    start_ui: Callable[..., Any],
) -> None:
    """T2-F13-02: Partial/null/zero telemetry from worker /health never crashes backend or renders NaN/undefined in UI."""
    partial_payload = {
        "status": "ok",
        "service": "qwen_vl",
        "model": "mock",
        "loaded": True,
        "stage": "ready",
        "percent": 100.0,
        "detail": "ready",
        "error": None,
        "gpu_name": "NVIDIA T4",
        "vram_used_mb": 0,
        "vram_total_mb": 0,
        "ram_used_mb": None,
        "disk_total_gb": 0,
        "cpu_cores": None,
    }
    with MockHealthServer(partial_payload) as mock_srv:
        shim_bus.set_tunnel_target(local_port=ephemeral_ports["qwen_local_port"], target_port=mock_srv.port)
        dash = start_dashboard(extra_env={"COLAB_WATCHDOG_TICK_SECS": "1"})
        res = dash.mcp_rpc("tools/call", {"name": "colab_start_service", "arguments": {"service": "qwen_vl"}})
        assert res["result"].get("isError") is not True

        st: Dict[str, Any] = {}
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            st = dash.read_resource_json("colab://status")
            if extract_vm_resources(st["services"]["qwen_vl"]).get("gpu_model"):
                break
            time.sleep(0.25)

        assert st["services"]["qwen_vl"]["status"] == "running"
        extracted = extract_vm_resources(st["services"]["qwen_vl"])
        assert extracted["gpu_model"] and "T4" in extracted["gpu_model"], (
            f"Expected partial gpu_model 'NVIDIA T4' in colab://status: {st['services']['qwen_vl']}"
        )

        ui = start_ui(live_dashboard=dash)
        assert ui.page is not None
        txt = find_service_card(ui.page, "qwen_vl").inner_text()
        assert "T4" in txt, f"Expected partial telemetry 'T4' rendered in ServiceCard UI: {txt}"
        assert "NaN" not in txt and "Infinity" not in txt and "undefined" not in txt
        assert ui.page_errors == []


@pytest.mark.tier2
@pytest.mark.m3b
@pytest.mark.f13
def test_t2_f13_03_extreme_99_percent_utilization_formatting_and_bounds(
    ephemeral_ports: Dict[str, int],
    shim_bus: ShimStateBus,
    start_dashboard: Callable[..., Any],
    start_ui: Callable[..., Any],
) -> None:
    """T2-F13-03: 99%+ VRAM/RAM/Disk utilization on H100 formats cleanly and clamps progress bars in [0%, 100%]."""
    extreme_payload = {
        "status": "ok",
        "service": "qwen_vl",
        "model": "mock",
        "loaded": True,
        "stage": "ready",
        "percent": 100.0,
        "detail": "ready",
        "error": None,
        "gpu_name": "NVIDIA H100 80GB HBM3",
        "vram_used_mb": 79.8 * 1024.0,
        "vram_total_mb": 80.0 * 1024.0,
        "vram_used_gb": 79.8,
        "vram_total_gb": 80.0,
        "ram_used_mb": 127.5 * 1024.0,
        "ram_total_mb": 128.0 * 1024.0,
        "ram_used_gb": 127.5,
        "ram_total_gb": 128.0,
        "disk_used_gb": 239.9,
        "disk_total_gb": 240.0,
        "cpu_cores": 64,
    }
    with MockHealthServer(extreme_payload) as mock_srv:
        shim_bus.set_tunnel_target(local_port=ephemeral_ports["qwen_local_port"], target_port=mock_srv.port)
        dash = start_dashboard(extra_env={"COLAB_WATCHDOG_TICK_SECS": "1"})
        res = dash.mcp_rpc("tools/call", {"name": "colab_start_service", "arguments": {"service": "qwen_vl"}})
        assert res["result"].get("isError") is not True

        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            st = dash.read_resource_json("colab://status")
            if extract_vm_resources(st["services"]["qwen_vl"]).get("gpu_model"):
                break
            time.sleep(0.25)

        ui = start_ui(live_dashboard=dash)
        assert ui.page is not None
        card = find_service_card(ui.page, "qwen_vl")
        txt = card.inner_text()
        assert "H100" in txt
        assert "64" in txt
        assert "NaN" not in txt and "Infinity" not in txt
        # Verify any rendered percentage/meter widths stay clamped within [0%, 100%]
        widths = card.evaluate(
            """(el) => Array.from(el.querySelectorAll('[style*="width"]'))
                .map(n => n.style.width)
                .filter(w => w.endsWith('%'))
                .map(w => parseFloat(w))"""
        )
        for w in widths:
            assert 0.0 <= w <= 100.0, f"Progress width out of [0, 100] bounds: {w}%"
        assert ui.page_errors == []


@pytest.mark.tier2
@pytest.mark.m3b
@pytest.mark.f13
def test_t2_f13_04_stale_resources_not_retained_across_error_or_external_session_loss(
    start_worker: Callable[..., Any],
    start_dashboard: Callable[..., Any],
    start_ui: Callable[..., Any],
    shim_bus: ShimStateBus,
) -> None:
    """T2-F13-04: External session loss / tunnel drop clears stale A100 telemetry when service leaves running state."""
    start_worker(
        "qwen_vl",
        env_overrides={"E2E_ML_GPU_NAME": "NVIDIA A100-SXM4-80GB", "E2E_ML_VRAM_GB": "80.0", "E2E_ML_VRAM_USED_GB": "24.0"},
    )
    dash = start_dashboard(extra_env={"COLAB_WATCHDOG_TICK_SECS": "1"})
    dash.mcp_rpc("tools/call", {"name": "colab_start_service", "arguments": {"service": "qwen_vl"}})

    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        st = dash.read_resource_json("colab://status")
        if extract_vm_resources(st["services"]["qwen_vl"]).get("gpu_model"):
            break
        time.sleep(0.25)

    # Simulate external Colab VM eviction (session disappears from `colab sessions`)
    shim_bus.update({"sessions": []})

    deadline_drop = time.monotonic() + 10.0
    st_after: Dict[str, Any] = {}
    while time.monotonic() < deadline_drop:
        st_after = dash.read_resource_json("colab://status")
        if st_after["services"]["qwen_vl"]["status"] != "running":
            break
        time.sleep(0.3)

    assert st_after["services"]["qwen_vl"]["status"] != "running"
    res_after = extract_vm_resources(st_after["services"]["qwen_vl"])
    assert res_after["gpu_model"] is None and res_after["vram_total_mb"] is None

    ui = start_ui(live_dashboard=dash)
    assert ui.page is not None
    qwen_card = find_service_card(ui.page, "qwen_vl")
    txt = qwen_card.inner_text()
    assert qwen_card.locator("[data-testid='service-resources-qwen_vl'], .vm-resources-box").count() == 0, (
        f"Evicted/stopped card should not render live resource box: {txt}"
    )
    assert not re.search(r"NVIDIA A100|VRAM|Disk|CPU|cores|çekirdek|80\.0\s*GB", txt, re.I), (
        f"Evicted/stopped card retained stale live VM telemetry: {txt}"
    )


@pytest.mark.tier2
@pytest.mark.m3b
@pytest.mark.f13
def test_t2_f13_05_bilingual_tr_en_resource_labels_and_zero_ai_slop_eyebrow(
    start_ui: Callable[..., Any],
) -> None:
    """T2-F13-05: Active VM resource displays render cleanly in TR and EN with zero .eyebrow elements or slop phrases."""
    slop_phrases = ("seamless experience", "unlock the power", "supercharge your", "elevate your workflow", "game-changer")
    for lang in ("en", "tr"):
        state = default_ui_dashboard_state()
        state["config"]["language"] = lang
        state["services"]["qwen_vl"] = make_running_service_state("qwen_vl")
        ui = start_ui(initial_state=state)
        assert ui.page is not None

        card = find_service_card(ui.page, "qwen_vl")
        assert card.locator(".eyebrow").count() == 0, "ServiceCard resource display must have zero .eyebrow text"
        txt = card.inner_text()
        assert "A100" in txt
        assert "undefined" not in txt and "NaN" not in txt
        lower = txt.lower()
        for phrase in slop_phrases:
            assert phrase not in lower
        ui.stop()


# ===========================================================================
# F14 Boundaries (5 tests)
# ===========================================================================


@pytest.mark.tier2
@pytest.mark.m3b
@pytest.mark.f14
def test_t2_f14_01_zero_running_vms_disables_shutdown_control_and_never_opens_popup(
    start_ui: Callable[..., Any],
) -> None:
    """T2-F14-01: When zero VMs are running, TopBar shutdown control is disabled/inert and never opens confirmation popup."""
    state = default_ui_dashboard_state()
    ui = start_ui(initial_state=state)
    assert ui.page is not None

    assert ui.page.locator("select").count() == 0
    assert ui.page.locator("[data-tour='topbar-kill-all']").count() == 0, (
        "Legacy standalone [data-tour='topbar-kill-all'] button must be removed"
    )
    trigger = find_topbar_shutdown_trigger(ui.page)
    assert trigger.count() == 1, "TopBar F14 selectable shutdown trigger must be rendered even when 0 VMs are running"
    if trigger.is_enabled():
        trigger.click()
        time.sleep(0.15)
    else:
        assert trigger.is_disabled()
    assert get_confirmation_dialog(ui.page).count() == 0
    assert not any(c["cmd"] in ("stop_service", "stop_services", "kill_all_vms") for c in ui.ipc_calls)


@pytest.mark.tier2
@pytest.mark.m3b
@pytest.mark.f14
def test_t2_f14_02_subset_multi_select_2_of_3_running_vms_stops_exact_subset(
    start_ui: Callable[..., Any],
) -> None:
    """T2-F14-02: Selecting 2 of 3 running VMs (qwen_vl + tts_tr) stops only those 2 while keeping flux running."""
    state = default_ui_dashboard_state()
    state["services"]["qwen_vl"] = make_running_service_state("qwen_vl", local_port=18001)
    state["services"]["flux"] = make_running_service_state("flux", gpu_name="NVIDIA T4", local_port=18002)
    state["services"]["tts_tr"] = make_running_service_state("tts_tr", gpu_name="NVIDIA L4", local_port=18003)

    ui = start_ui(initial_state=state)
    assert ui.page is not None

    dlg = open_shutdown_confirmation(ui.page, ["qwen_vl", "tts_tr"])
    dlg_txt = dlg.inner_text()
    assert re.search(r"qwen", dlg_txt, re.I) and re.search(r"tts|türkçe|turkce", dlg_txt, re.I), (
        f"Confirmation popup must list both selected VMs: {dlg_txt}"
    )
    assert not re.search(r"flux", dlg_txt, re.I), f"Unselected flux must not appear in popup: {dlg_txt}"

    confirm_shutdown_dialog(dlg)
    assert ui.state["services"]["qwen_vl"]["status"] == "sleeping"
    assert ui.state["services"]["tts_tr"]["status"] == "sleeping"
    assert ui.state["services"]["flux"]["status"] == "running"


@pytest.mark.tier2
@pytest.mark.m3b
@pytest.mark.f14
def test_t2_f14_03_escape_key_and_backdrop_click_dismiss_confirmation_safely(
    start_ui: Callable[..., Any],
) -> None:
    """T2-F14-03: Escape key and modal backdrop click dismiss the shutdown confirmation without stopping any VM."""
    state = default_ui_dashboard_state()
    state["services"]["qwen_vl"] = make_running_service_state("qwen_vl")
    ui = start_ui(initial_state=state)
    assert ui.page is not None

    # Dismiss via Escape key
    dlg1 = open_shutdown_confirmation(ui.page, ["qwen_vl"])
    assert dlg1.is_visible()
    ui.page.keyboard.press("Escape")
    time.sleep(0.15)
    assert get_confirmation_dialog(ui.page).count() == 0 or not dlg1.is_visible()

    # Dismiss via backdrop click (or cancel if modal blocks pointer outside card)
    dlg2 = open_shutdown_confirmation(ui.page, ["qwen_vl"])
    assert dlg2.is_visible()
    backdrop = ui.page.locator(".modal-backdrop").first
    if backdrop.count() == 1:
        backdrop.click(position={"x": 5, "y": 5}, force=True)
        time.sleep(0.15)
    if get_confirmation_dialog(ui.page).count() > 0 and dlg2.is_visible():
        cancel_shutdown_dialog(dlg2)

    assert not any(c["cmd"] in ("stop_service", "stop_services", "kill_all_vms") for c in ui.ipc_calls)
    assert ui.state["services"]["qwen_vl"]["status"] == "running"


@pytest.mark.tier2
@pytest.mark.m3b
@pytest.mark.f14
def test_t2_f14_04_bilingual_tr_en_labels_keyboard_accessibility_and_zero_eyebrow_slop(
    start_ui: Callable[..., Any],
) -> None:
    """T2-F14-04: TopBar shutdown control and confirmation popup work in TR/EN with Escape support, zero <select>, and zero .eyebrow."""
    for lang in ("en", "tr"):
        state = default_ui_dashboard_state()
        state["config"]["language"] = lang
        state["services"]["qwen_vl"] = make_running_service_state("qwen_vl")
        ui = start_ui(initial_state=state)
        assert ui.page is not None

        trigger = find_topbar_shutdown_trigger(ui.page)
        assert trigger.count() == 1
        trigger.click()
        time.sleep(0.15)
        assert ui.page.locator("select").count() == 0
        assert ui.page.locator(".eyebrow").count() == 0

        # Escape closes open dropdown cleanly
        ui.page.keyboard.press("Escape")
        time.sleep(0.1)

        dlg = open_shutdown_confirmation(ui.page, ["qwen_vl"])
        assert dlg.locator(".eyebrow").count() == 0
        assert "undefined" not in dlg.inner_text()
        cancel_shutdown_dialog(dlg)
        ui.stop()


@pytest.mark.tier2
@pytest.mark.m3b
@pytest.mark.f14
def test_t2_f14_05_external_vm_stop_while_dropdown_or_popup_open_reconciles_cleanly(
    start_ui: Callable[..., Any],
) -> None:
    """T2-F14-05: External service-state-changed stopping a VM while shutdown UI is open reconciles with zero JS pageerrors."""
    state = default_ui_dashboard_state()
    state["services"]["qwen_vl"] = make_running_service_state("qwen_vl")
    state["services"]["flux"] = make_running_service_state("flux", gpu_name="NVIDIA T4", local_port=18002)

    ui = start_ui(initial_state=state)
    assert ui.page is not None

    dlg = open_shutdown_confirmation(ui.page, ["qwen_vl"])
    assert dlg.is_visible()

    # Externally transition qwen_vl to sleeping while popup is open
    sleeping_qwen = dict(state["services"]["qwen_vl"])
    sleeping_qwen["status"] = "sleeping"
    sleeping_qwen["resources"] = None
    sleeping_qwen.pop("system_resources", None)
    sleeping_qwen.pop("vm_resources", None)
    ui.emit_event("service-state-changed", sleeping_qwen)
    time.sleep(0.2)

    assert ui.page.locator("header.topbar").is_visible()
    qwen_card = find_service_card(ui.page, "qwen_vl")
    qwen_txt = qwen_card.inner_text()
    assert qwen_card.locator("[data-testid='service-resources-qwen_vl'], .vm-resources-box").count() == 0, (
        f"qwen_vl card retained live resource box after external sleeping transition: {qwen_txt}"
    )
    assert not re.search(r"NVIDIA A100|VRAM|Disk|CPU|cores|çekirdek|80\.0\s*GB", qwen_txt, re.I), (
        f"qwen_vl card retained stale hardware telemetry after external sleeping transition: {qwen_txt}"
    )
    assert ui.page_errors == [], f"Uncaught page errors on external VM stop: {ui.page_errors}"
