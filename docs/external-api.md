# External HTTP API contract

Colab Dashboard's Rust backend exposes a local HTTP API for compatible clients and the optional
browser integration view. The desktop app continues to use its existing Tauri command interface;
the browser view is a separate Vite entry that calls this HTTP API and does not invoke Tauri.

## Listener and transport

- The app binds its API listener to `127.0.0.1` on the configured `api_port` (default `8765`).
- The MCP server listens on the configured `mcp_port` (default `8766`), or shares `api_port` when
  configured to do so.
- The current API router enables CORS for browser clients. CORS is not authentication. Keep the API
  on loopback; do not expose it directly to a LAN or the public internet.
- The browser integration view allows `http://localhost`, `http://127.0.0.1`, or `http://[::1]`.
  Remote API URLs must use HTTPS. A remote deployment must provide its own TLS and access-control
  boundary rather than exposing the local listener.
- Browser access from a secure remote origin to loopback may be blocked or require explicit browser
  Local Network Access permission. Remote T3 Code sessions need a secure tunnel/proxy design; this
  local browser view does not bypass that boundary.

## Authentication

When `api_key` is configured, protected routes accept either:

```http
Authorization: Bearer <api-key>
```

or:

```http
x-api-key: <api-key>
```

The browser integration uses the Bearer header. It does not save the key to local storage,
session storage, cookies, URLs, or logs; the key exists only in page memory and is sent only to the
configured API origin. Requests are made without browser credentials/cookies. If authentication
has been disabled in Settings, protected routes are unauthenticated; use that mode only while the
listener remains loopback-only.

## Stable endpoints

| Method | Path | Authentication | Purpose |
| --- | --- | --- | --- |
| `GET` | `/health` | None | Basic process health and current service state |
| `GET` | `/openai/v1/models` | API key, when configured | OpenAI-compatible catalog plus Colab model metadata |
| `GET` | `/openai/v1/services/status` | API key, when configured | Runtime status for each managed service |
| `GET` | `/v1/models` | API key, when configured | Alias for the model catalog |
| `GET` | `/v1/services/status` | API key, when configured | Alias for service status |
| `POST` | `/openai/v1/chat/completions` | API key, when configured | OpenAI-compatible chat and vision inference (SSE supported) |
| `POST` | `/openai/v1/images/generations` | API key, when configured | Image generation |
| `POST` | `/openai/v1/audio/speech` | API key, when configured | Text-to-speech |
| `POST` | `/mcp` | API key, when configured | MCP JSON-RPC endpoint (when MCP shares the API listener) |

`/v1/chat/completions`, `/v1/images/generations`, and `/v1/audio/speech` are backward-compatible
aliases. The separate MCP listener uses `POST /mcp` on `mcp_port`. OpenAI- and Anthropic-compatible
client APIs remain available at `/openai/v1` and `/anthropic` respectively.

## Response examples

`GET /openai/v1/services/status` returns a `services` object keyed by service id. Each value
contains `status` (`sleeping`, `starting`, `running`, `stopping`, or `error`), `active_model_id`,
`tunnel_connected`, `progress`, and optional VM `resources` and `error_message` fields.

`GET /openai/v1/models` follows the OpenAI list shape and adds Colab metadata to each entry:
`service`, `status`, `name`, `hf_repo`, `recommended_gpu`, `supports_vision`, and
`supports_voice_clone`.

Missing or invalid keys return HTTP `401` with a JSON error. Inference calls may return `503` while
a runtime is starting or sleeping with auto-wake disabled; clients should display the returned
error and allow retry after the service becomes ready.

## Browser view

Run `cd ui && bun run dev:integration` and visit `http://127.0.0.1:5174/integration.html` while
Colab Dashboard is running. Production builds emit `ui/dist/integration.html` alongside the
unchanged desktop `ui/dist/index.html`. Host the integration page only from a trusted local origin;
do not place a user's API key in a URL, query string, or shared frontend configuration.
