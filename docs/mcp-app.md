# GPU Collab MCP App

Colab Dashboard's MCP server exposes its GPU panel as an
[MCP App](https://github.com/modelcontextprotocol/ext-apps): one read-only tool plus a `ui://` HTML
resource. Hosts that implement the MCP Apps extension (`io.modelcontextprotocol/ui`, protocol
`2026-01-26`), such as T3 Code, render the resource in a sandboxed frame below the tool call. The
app calls the same tool to refresh.

The app is a separate document from the desktop UI. It loads no Tauri APIs and makes no HTTP
requests; every value it shows comes from a tool result.

## What the panel shows

- **GPU summary**: active GPU names, VRAM used / total with a usage bar, compute-unit balance and
  burn rate.
- **Services**: status, active model, tunnel state, boot progress, error message, and VM resources
  (GPU, VRAM, RAM, disk, vCPU) for `qwen_vl`, `flux` and `tts_tr`.
- **Model catalog**: name, id, service, recommended GPU, VRAM size, Vision / Voice clone badges,
  an Active badge for loaded models, and a filter by service.
- **States**: loading skeleton, refresh in flight, error banner with Retry, stale-data notice, and a
  full-screen toggle where the host offers one.

## Contract

### Tool

`tools/list` includes `colab_gpu_panel`:

```json
{
  "name": "colab_gpu_panel",
  "title": "GPU Collab panel",
  "description": "Open the GPU Collab panel: live GPU status, VRAM usage, service health, compute-unit balance, and the model catalog. Read-only; call again to refresh.",
  "annotations": { "title": "GPU Collab panel", "readOnlyHint": true, "destructiveHint": false, "idempotentHint": true, "openWorldHint": false },
  "inputSchema": { "type": "object", "properties": {} },
  "_meta": {
    "ui": { "resourceUri": "ui://colab-dashboard/gpu-panel", "visibility": ["model", "app"] },
    "ui/resourceUri": "ui://colab-dashboard/gpu-panel"
  }
}
```

`visibility` lets the model open the panel and lets the app call the tool again to refresh.

### Resource

`resources/list` includes `ui://colab-dashboard/gpu-panel` with mime type
`text/html;profile=mcp-app`. `resources/read` returns the panel document as `text`. The document is
`ui/mcp-app/gpu-panel.html`, embedded into the binary at build time.

### Tool result

`tools/call` returns the snapshot twice: as pretty-printed JSON in `content[0].text` for hosts that
only read text, and as `structuredContent` for the app.

```json
{
  "generated_at": "2026-12-12T18:00:00+00:00",
  "summary": { "total": 3, "running": 1, "starting": 0, "stopping": 0, "sleeping": 1, "error": 1 },
  "services": [
    {
      "id": "qwen_vl",
      "label": "Chat & Vision",
      "status": "running",
      "active_model_id": "huihui-qwen38-27b-abliterated",
      "tunnel_connected": true,
      "error_message": null,
      "started_at": "2026-12-12T17:30:00+00:00",
      "progress": { "stage": "ready", "percent": 100.0, "detail": null },
      "resources": { "gpu_name": "Tesla T4", "vram_used_gb": 12.5, "vram_total_gb": 15.0, "ram_used_gb": 5.1, "ram_total_gb": 12.9, "disk_used_gb": 20.0, "disk_total_gb": 78.0, "cpu_cores": 2 }
    }
  ],
  "usage": { "balance_cu": 42.5, "usage_rate_per_hour": 1.25, "active_assignments": 1, "session_cu_spent": 0.4, "daily_cu_spent": 2.0, "guardrail_triggered": false, "guardrail_reason": null, "last_refreshed_at": null },
  "models": [
    { "id": "huihui-qwen38-27b-abliterated", "service": "qwen_vl", "name": "Huihui Qwen3.8 27B (Abliterated)", "hf_repo": "huihui-ai/Huihui-Qwen3.8-27B-abliterated", "recommended_gpu": "A100", "vram_gb": 27.0, "supports_vision": true, "supports_voice_clone": false, "active": true }
  ]
}
```

The other tools keep their text-only result shape.

### Messages the app exchanges with its host

The app speaks the MCP Apps UI protocol over `postMessage` with its parent window:

| Direction | Message | Purpose |
| --- | --- | --- |
| app → host | `ui/initialize` | Handshake; declares `inline` and `fullscreen` display modes |
| app → host | `ui/notifications/initialized` | Ready; the host then forwards the tool result |
| host → app | `ui/notifications/tool-result` | Result of the tool call that opened the panel |
| host → app | `ui/notifications/host-context-changed` | Theme, style variables, display mode |
| app → host | `tools/call` (`colab_gpu_panel`) | Refresh |
| app → host | `ui/request-display-mode` | Enter or leave full screen |
| app → host | `ui/notifications/size-changed` | Reported document height |
| host → app | `ui/resource-teardown` | The app answers with an empty result |

If the host forwards no tool result (for example the call is still running), the app fetches the
snapshot itself shortly after the handshake.

## Using it in T3 Code

1. In Colab Dashboard, set an API key in Settings and keep the MCP server enabled. The key protects
   the MCP endpoint; without one the endpoint is open on loopback.
2. Register the server with the agent T3 Code runs. In T3 Code versions with **Settings → Tools**,
   add a server and store the key as a T3 Code secret:

   ```json
   {
     "mcpServers": {
       "colab-dashboard": {
         "url": "http://127.0.0.1:8766/mcp",
         "headers": { "Authorization": "Bearer ${COLAB_DASHBOARD_API_KEY}" }
       }
     }
   }
   ```

   Or register it with the agent's own CLI:

   ```sh
   codex mcp add colab-dashboard --url http://127.0.0.1:8766/mcp --bearer-token-env-var COLAB_DASHBOARD_API_KEY
   claude mcp add --transport http colab-dashboard http://127.0.0.1:8766/mcp --header "Authorization: Bearer $COLAB_DASHBOARD_API_KEY"
   ```

   A stdio transport works too: `colab-dashboard --mcp`.
3. Start a new agent session and ask it to open the GPU Collab panel. The agent calls
   `colab_gpu_panel` and the panel appears under the tool call. T3 Code's expand button and the
   panel's own full-screen button both work.
4. The refresh button calls `colab_gpu_panel` through the host. T3 Code requires the thread's agent
   session to be running for calls that start in the app.

## Security

- **The API key never reaches the app.** The MCP server authenticates the host, and the app only
  receives tool results. It needs no `connectDomains` in its content security policy.
- **Read-only.** The tool only reads dashboard state. Colab Dashboard's approval gate does not
  apply to it, and T3 Code treats it as read-only because of `annotations.readOnlyHint`.
- **Minimal data.** The snapshot contains service state, usage totals and the model catalog. It
  excludes account emails, raw CLI output and configuration.
- **Sandboxed.** T3 Code loads the document with `sandbox="allow-scripts allow-forms"` in an opaque
  origin and injects a `default-src 'none'` content security policy. The document references
  nothing external and renders every value as text.
- **Audited.** Each panel refresh is an MCP call and appears on the MCP page's activity list.
- **Loopback.** The MCP listener binds to `127.0.0.1`. Do not expose it to a LAN or the internet;
  a remote host needs its own TLS and access-control boundary.

## Limits

- Stock T3 Code renders MCP Apps inside a thread. There is no global launcher that opens the panel
  in the right sidebar; that needs a change in T3 Code itself.
- Interacting with the panel needs a running agent session in the thread.
- The panel shows cached dashboard state. It does not run `colab usage`; use `colab_status` with
  `refresh_usage` for a fresh balance.
