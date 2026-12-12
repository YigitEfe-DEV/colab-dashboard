//! MCP App surface for the GPU Collab panel.
//!
//! The MCP server exposes one read-only tool, `colab_gpu_panel`, that returns
//! the live dashboard state as structured content and points at a `ui://` HTML
//! resource. Hosts that implement the MCP Apps extension (`io.modelcontextprotocol/ui`,
//! for example T3 Code) render that resource in a sandboxed frame and let it call
//! the same tool to refresh. The app never talks to the HTTP API, so the API key
//! stays inside the MCP server.

use crate::config::ServiceId;
use crate::state::{AppState, ServiceStatus};
use chrono::Utc;
use serde_json::{json, Value};

pub const GPU_PANEL_TOOL: &str = "colab_gpu_panel";
pub const GPU_PANEL_RESOURCE_URI: &str = "ui://colab-dashboard/gpu-panel";
pub const GPU_PANEL_MIME_TYPE: &str = "text/html;profile=mcp-app";
pub const GPU_PANEL_HTML: &str = include_str!("../../ui/mcp-app/gpu-panel.html");

fn service_label(id: ServiceId) -> &'static str {
    match id {
        ServiceId::QwenVl => "Chat & Vision",
        ServiceId::Flux => "Image generation",
        ServiceId::TtsTr => "Turkish speech",
    }
}

/// Tool definition for the panel. `_meta.ui` follows the MCP Apps extension:
/// `resourceUri` links the tool to its UI, `visibility` lets both the model and
/// the app call it (the app calls it to refresh).
pub fn gpu_panel_tool_definition() -> Value {
    json!({
        "name": GPU_PANEL_TOOL,
        "title": "GPU Collab panel",
        "description": "Open the GPU Collab panel: live GPU status, VRAM usage, service health, compute-unit balance, and the model catalog. Read-only; call again to refresh.",
        "annotations": {
            "title": "GPU Collab panel",
            "readOnlyHint": true,
            "destructiveHint": false,
            "idempotentHint": true,
            "openWorldHint": false
        },
        "inputSchema": { "type": "object", "properties": {} },
        "_meta": {
            "ui": {
                "resourceUri": GPU_PANEL_RESOURCE_URI,
                "visibility": ["model", "app"]
            },
            "ui/resourceUri": GPU_PANEL_RESOURCE_URI
        }
    })
}

pub fn gpu_panel_resource() -> Value {
    json!({
        "uri": GPU_PANEL_RESOURCE_URI,
        "name": "GPU Collab panel",
        "title": "GPU Collab panel",
        "mimeType": GPU_PANEL_MIME_TYPE,
        "description": "Interactive panel with GPU status, VRAM usage, service health, and the model catalog."
    })
}

pub fn gpu_panel_resource_contents() -> Value {
    json!({
        "contents": [{
            "uri": GPU_PANEL_RESOURCE_URI,
            "mimeType": GPU_PANEL_MIME_TYPE,
            "text": GPU_PANEL_HTML
        }]
    })
}

/// Live panel payload. Only dashboard state is included: no account emails,
/// no raw CLI output, and no configuration secrets.
pub async fn gpu_panel_snapshot(state: &AppState) -> Value {
    let services = state.services.read().await.clone();
    let usage = state.usage.read().await.clone();
    let catalog = state.get_catalog().await;

    let mut rows = Vec::with_capacity(ServiceId::all().len());
    let (mut running, mut starting, mut stopping, mut sleeping, mut error) = (0, 0, 0, 0, 0);
    for id in ServiceId::all() {
        let Some(rt) = services.get(&id) else {
            continue;
        };
        match rt.status {
            ServiceStatus::Running => running += 1,
            ServiceStatus::Starting => starting += 1,
            ServiceStatus::Stopping => stopping += 1,
            ServiceStatus::Sleeping => sleeping += 1,
            ServiceStatus::Error => error += 1,
        }
        rows.push(json!({
            "id": id.as_str(),
            "label": service_label(id),
            "status": rt.status,
            "active_model_id": rt.active_model_id,
            "tunnel_connected": rt.tunnel_connected,
            "error_message": rt.error_message,
            "started_at": rt.started_at,
            "progress": {
                "stage": rt.progress.stage,
                "percent": rt.progress.percent,
                "detail": rt.progress.detail
            },
            "resources": rt.resources
        }));
    }

    let active_models: Vec<&str> = services
        .values()
        .filter_map(|rt| rt.active_model_id.as_deref())
        .collect();
    let models: Vec<Value> = catalog
        .iter()
        .map(|model| {
            json!({
                "id": model.id,
                "service": model.service.as_str(),
                "name": model.name,
                "hf_repo": model.hf_repo,
                "recommended_gpu": model.recommended_gpu,
                "vram_gb": model.vram_gb,
                "supports_vision": model.supports_vision,
                "supports_voice_clone": model.supports_voice_clone,
                "active": active_models.contains(&model.id.as_str())
            })
        })
        .collect();

    json!({
        "generated_at": Utc::now().to_rfc3339(),
        "summary": {
            "total": rows.len(),
            "running": running,
            "starting": starting,
            "stopping": stopping,
            "sleeping": sleeping,
            "error": error
        },
        "services": rows,
        "usage": {
            "balance_cu": usage.balance_cu,
            "usage_rate_per_hour": usage.usage_rate_per_hour,
            "active_assignments": usage.active_assignments,
            "session_cu_spent": usage.session_cu_spent,
            "daily_cu_spent": usage.daily_cu_spent,
            "guardrail_triggered": usage.guardrail_triggered,
            "guardrail_reason": usage.guardrail_reason,
            "last_refreshed_at": usage.last_refreshed_at
        },
        "models": models
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn panel_document_is_self_contained() {
        assert!(GPU_PANEL_HTML.starts_with("<!doctype html>"));
        assert!(GPU_PANEL_HTML.len() < 5 * 1024 * 1024);
        // Hosts load the document in a sandbox with `default-src 'none'`, so it
        // must not reference anything outside itself or reach the network.
        for forbidden in [
            "http://",
            "https://",
            "fetch(",
            "XMLHttpRequest",
            "WebSocket",
            "eval(",
            "innerHTML",
            "@import",
            "<link",
            "<img",
            "<iframe",
        ] {
            assert!(
                !GPU_PANEL_HTML.contains(forbidden),
                "panel document must not contain {forbidden}"
            );
        }
    }

    #[test]
    fn panel_tool_is_read_only_and_app_callable() {
        let tool = gpu_panel_tool_definition();
        assert_eq!(tool["name"], GPU_PANEL_TOOL);
        assert_eq!(tool["annotations"]["readOnlyHint"], json!(true));
        assert_eq!(tool["_meta"]["ui"]["resourceUri"], GPU_PANEL_RESOURCE_URI);
        assert_eq!(tool["_meta"]["ui"]["visibility"], json!(["model", "app"]));
    }

    #[tokio::test]
    async fn snapshot_reports_every_service_in_a_stable_order() {
        let state = AppState::new(crate::config::AppConfig::default());
        let snapshot = gpu_panel_snapshot(&state).await;
        let ids: Vec<&str> = snapshot["services"]
            .as_array()
            .unwrap()
            .iter()
            .map(|service| service["id"].as_str().unwrap())
            .collect();
        assert_eq!(ids, ["qwen_vl", "flux", "tts_tr"]);
        assert_eq!(snapshot["summary"]["sleeping"], 3);
        assert!(!snapshot["models"].as_array().unwrap().is_empty());
    }
}
