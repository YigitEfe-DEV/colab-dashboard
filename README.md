# Colab Dashboard

Colab Dashboard is an open-source desktop app (Tauri v2, Rust, React) that runs Google Colab GPU runtimes (`T4`, `L4`, `A100`, `H100`) behind dual local OpenAI-compatible (`http://127.0.0.1:8765/openai/v1`, with `/v1` compatibility) and Anthropic-compatible (`http://127.0.0.1:8765/anthropic`) routers on a single configurable port protected by local API key authentication. It includes per-service idle shutdown, Compute Unit (CU) spend limits, live VM system resources, selectable VM shutdown controls, Google Drive model weight caching, redacted diagnostic log exports, and an interactive spotlight tour.

Türkçe özet: Colab Dashboard, Google Colab GPU oturumlarını (`T4`, `L4`, `A100`, `H100`) tek bir yapılandırılabilir yerel port üzerinde yerel API anahtarı doğrulamalı OpenAI uyumlu (`/openai/v1` ve `/v1`) ve Anthropic uyumlu (`/anthropic`) yönlendiriciler aracılığıyla yöneten açık kaynaklı bir masaüstü uygulamasıdır. Servis bazlı boşta kapanma süresi, Compute Unit (CU) harcama limiti, canlı VM donanım kaynakları, seçilebilir VM kapatma, Google Drive model önbellekleme, hassas veri maskelemeli log dışa aktarımı ve etkileşimli arayüz turu içerir.

## What it runs

The app manages three independent Colab GPU workers over SSH tunnels:

1. Uncensored Multimodal Chat & Vision (`qwen_vl`, `/openai/v1/chat/completions`, `/v1/chat/completions`, and `/anthropic/v1/messages`, SSE streaming, tool calling, base64 and URL image inputs) — defaulting to `huihui-ai/Huihui-Qwen3.8-27B-abliterated` on A100/H100 with Gemma-4 and Qwen3-VL options for L4/T4.
2. Uncensored Image Generation (`flux`, `/openai/v1/images/generations` and `/v1/images/generations`, safety checker disabled, 4-bit NF4 support, automatic default LoRA and per-request Hugging Face LoRA loading) — defaulting to `unsloth/Krea-2-Turbo` paired with `Quiho/Krea2_TextFusion_Refusal-Reduction_LoRA_v1.0_lora` on A100/H100, alongside `OzzyGT/Krea_2_Turbo_bnb_nf4`, `MOSS-Image-SFT`, `Z-Image-Turbo`, `FLUX.2-dev-bnb-4bit`, `Chroma1-HD`, `FLUX.2-klein-4B`, and `FLUX.1-dev-bnb-4bit`.
3. Multi-model Turkish TTS (`tts_tr`, `/openai/v1/audio/speech` and `/v1/audio/speech`, WAV/MP3 output, zero-shot voice cloning on Chatterbox Multilingual, Coqui XTTS-v2, and F5-TTS Turkish, plus Meta MMS-TTS and Piper ONNX).

Incoming API calls wake a sleeping service automatically when auto-wake is enabled, and the background watchdog stops each VM after its configured idle timeout or when daily/session CU limits are reached. Model weights can be cached in Google Drive via `HF_HOME` and `TTS_HOME`, and custom Hugging Face repositories can be added from Settings.

## Interactive spotlight tour, multi-chat, MCP, and diagnostics export

- Concurrent multi-chat in the Chat & Vision playground saves threads to disk (`list_chats`, `create_chat`, `save_chat`, `rename_chat`, `delete_chat`) and keeps background streams running when you switch threads or views.
- Dual OpenAI & Anthropic routers share one user-configurable `api_port` (default `8765`) and local API key authentication (`Authorization: Bearer <key>` or `x-api-key: <key>`), ready for Codex / OpenAI SDKs (`/openai/v1`) and Claude Code (`/anthropic`).
- Built-in Model Context Protocol (MCP) server exposed over a configurable HTTP port (`POST http://127.0.0.1:8766/mcp` by default, hot-rebindable live from `MCP` or `Settings`, or shared with `api_port`) and stdio (`colab-dashboard --mcp`, optional `--port <PORT>` / `--url <URL>`) with 11 tools for VM lifecycle, model management, chat/vision, image generation, Turkish TTS, run history, and the GPU panel. The `MCP` page shows live calls, optional manual approval mode (`require_approval`), and copyable `mcp_config.json` snippets.
- On first visit to each view (`dashboard`, `chat`, `flux`, `tts`, `mcp`, `logs`, `settings`), a spotlight coachmark tour highlights active controls and saves section completion in `config.json`. Open the `?` menu in the top bar to replay any section or reset the full tour.
- The `Logs & Diagnostics` page filters live worker and CLI output by service, level, or search query, and exports `.log`, `.json`, or GitHub Issue Markdown reports (copy to clipboard or save to file). Before export, `hf_token`, `api_key`, Bearer tokens, `hf_*` tokens, OAuth codes, and OS home paths are automatically redacted.

## Machines & Credits page / Makineler & Kredi sayfası

- Lists **every** Colab runtime assigned to the active account via `colab sessions`, including ones opened outside the app (browser notebooks, plain `colab new`, other devices). Each machine is tagged `Dashboard`, `CLI`, or `External`.
- **Live load** (toggle, on by default while the page is open): every 20 s each machine is sampled through a separate, temporary Jupyter kernel (never the notebook's own kernel) for GPU utilisation, VRAM, temperature, power, CPU %, RAM, disk, and VM uptime; the kernel is shut down right after. Sampling may keep an idle browser runtime from timing out, so it only runs while the page is visible.
- **Stop** any machine after a confirmation: service VMs use the normal stop path, named CLI sessions use `colab stop`, and external runtimes are unassigned by endpoint through the `colab` CLI's own Python environment (same `--auth`/`--config` flags, so multi-account works).
- **CU history**: every usage refresh is thinned (≤ 1 sample / 5 min unless something changed) and stored per account in `<config>/colab-dashboard/usage_history/<account>.jsonl` (35-day retention). The page shows balance, current rate, spend in range, projected time to empty, a balance line chart, a per-period spend bar chart (24 h hourly, 7 d per 6 h, 30 d daily), and a table view. Balance increases are counted as top-ups, not negative spend.
- Tauri commands: `list_machines`, `stop_machine`, `probe_machine_load`, `get_usage_history`; event: `machines-updated`.

Türkçe: Yeni sayfa, uygulama dışında açılanlar dahil hesaptaki tüm açık makineleri, anlık GPU/CPU/RAM yükünü ve CU (kredi) tüketim geçmişini 24 saat / 7 gün / 30 gün grafikleriyle gösterir; makineler onayla durdurulabilir.

## Architecture

```mermaid
flowchart LR
    Client["OpenAI / Anthropic Client (Codex / Claude Code / WebUI / curl)"] -->|HTTP :8765 (/openai/v1 & /anthropic)| Gateway["Colab Dashboard (Rust Tauri v2 + Axum)"]
    Gateway -->|SSH Tunnel :18001| Qwen["Colab VM 1 (qwen_vl_server.py)"]
    Gateway -->|SSH Tunnel :18002| Flux["Colab VM 2 (flux_server.py)"]
    Gateway -->|SSH Tunnel :18003| TTS["Colab VM 3 (tts_turkish_server.py)"]
    Gateway -.->|15s Watchdog & CU Limit| CLI["google-colab-cli"]
```

## Verified model catalog (`colab-workers/models_catalog.json`)

| Service | Model ID | Hugging Face repo | Rec. GPU | VRAM | Notes |
| --- | --- | --- | --- | --- | --- |
| `qwen_vl` | `huihui-qwen38-27b-abliterated` *(Default)* | `huihui-ai/Huihui-Qwen3.8-27B-abliterated` | A100 | 20 GB | Quality-first abliterated 27B VLM (4-bit A100 / BF16 H100) |
| `qwen_vl` | `qwen38-27b-heretic-ara` | `trohrbaugh/Qwen3.8-27B-heretic-ara` | A100 | 20 GB | Heretic-ARA adaptive refusal-ablated 27B VLM |
| `qwen_vl` | `huihui-qwen3-vl-32b-abliterated` | `huihui-ai/Huihui-Qwen3-VL-32B-Instruct-abliterated` | A100 | 24 GB | High-capacity 32B uncensored VLM |
| `qwen_vl` | `qwen36-35b-a3b-text-abliterated` | `Bahushruth/Qwen3.6-35B-A3B-abliterated-v4` | H100 | 70 GB | Uncensored 35B MoE text-only reasoning LLM |
| `qwen_vl` | `gemma-4-12b-it-uncensored` | `TrevorJS/gemma-4-12B-it-uncensored` | L4 | 10 GB | Fast uncensored 12B multimodal Gemma 4 |
| `qwen_vl` | `huihui-qwen3-vl-8b-abliterated` | `huihui-ai/Huihui-Qwen3-VL-8B-Instruct-abliterated` | L4 | 18 GB | Balanced 8B uncensored VLM for L4/T4 |
| `qwen_vl` | `gemma-4-e4b-ultra-uncensored` | `llmfan46/gemma-4-E4B-it-ultra-uncensored-heretic` | T4 | 6 GB | Lightweight uncensored Gemma 4 E4B VLM |
| `qwen_vl` | `huihui-qwen3-vl-4b-abliterated` | `huihui-ai/Huihui-Qwen3-VL-4B-Instruct-abliterated` | T4 | 6 GB | Ultra-fast 4B uncensored VLM for T4 |
| `flux` | `krea-2-turbo-uncensored` *(Default)* | `unsloth/Krea-2-Turbo` | A100 | 34 GB | 8-step Krea 2 + `Quiho/Krea2_TextFusion_Refusal-Reduction_LoRA_v1.0_lora` |
| `flux` | `krea-2-turbo-bnb-4bit` | `OzzyGT/Krea_2_Turbo_bnb_nf4` | L4 | 12 GB | 4-bit NF4 Krea-2-Turbo + TextFusion refusal LoRA |
| `flux` | `moss-image-sft` | `OpenMOSS-Team/MOSS-Image-SFT` | L4 | 16 GB | Apache-2.0 native out-of-the-box uncensored model |
| `flux` | `z-image-turbo` | `Tongyi-MAI/Z-Image-Turbo` | L4 | 16 GB | Fast 8-step Apache-2.0 photorealistic generator |
| `flux` | `flux-2-dev-bnb-4bit` | `diffusers/FLUX.2-dev-bnb-4bit` | A100 | 24 GB | Pre-quantized 4-bit FLUX.2-dev (ungated) |
| `flux` | `chroma1-hd` | `lodestones/Chroma1-HD` | A100 | 28 GB | Fully uncensored Apache-2.0 FLUX-family + negative prompt |
| `flux` | `flux-2-klein-4b` | `black-forest-labs/FLUX.2-klein-4B` | T4 | 13 GB | Lightweight 4-step FLUX.2 model |
| `flux` | `flux-1-dev-bnb-4bit` | `diffusers/FLUX.1-dev-bnb-4bit` | T4 | 12 GB | Legacy 4-bit NF4 FLUX.1-dev T4 fallback |
| `tts_tr` | `chatterbox-multilingual-tr` | `ResembleAI/chatterbox` | T4 | 4 GB | MIT, native Turkish `tr` + voice clone |
| `tts_tr` | `coqui-xtts-v2-tr` *(Default)* | `coqui/XTTS-v2` | T4 | 4 GB | Turkish + 6s reference voice clone |
| `tts_tr` | `f5-tts-turkish` | `marduk-ra/F5-TTS-Turkish` | T4 | 4 GB | Turkish fine-tuned F5-TTS + voice clone |
| `tts_tr` | `mms-tts-tur` | `facebook/mms-tts-tur` | T4 | 1 GB | Meta VITS Turkish TTS |
| `tts_tr` | `piper-tr-dfki` | `rhasspy/piper-voices` | T4 | 1 GB | ONNX `tr_TR-dfki-medium` voice |

## Reddit Research & Model Selection Rationale

Catalog defaults were selected using community benchmarks and ablation/censorship reports across `r/LocalLLaMA`, `r/StableDiffusion`, `r/comfyui`, and `abliterlitics.dev`:

- **Chat & Vision (`qwen_vl`)**: `huihui-ai/Huihui-Qwen3.8-27B-abliterated` (alongside `trohrbaugh/Qwen3.8-27B-heretic-ara` and `Huihui-Qwen3-VL-32B-Instruct-abliterated`) delivers substantially stronger multi-turn instruction adherence, tool-calling accuracy, and vision reasoning than older Qwen2.5-VL 7B checkpoints while maintaining low refusal rates on A100/H100 GPUs. For L4 and T4 tiers, `TrevorJS/gemma-4-12B-it-uncensored`, `huihui-ai/Huihui-Qwen3-VL-8B-Instruct-abliterated`, `llmfan46/gemma-4-E4B-it-ultra-uncensored-heretic`, and `huihui-ai/Huihui-Qwen3-VL-4B-Instruct-abliterated` preserve lightweight uncensored multimodal capability.
- **Image Generation (`flux`)**: `unsloth/Krea-2-Turbo` paired with `Quiho/Krea2_TextFusion_Refusal-Reduction_LoRA_v1.0_lora` (and `OzzyGT/Krea_2_Turbo_bnb_nf4` for L4/T4) provides 8-step photorealistic output with native `Krea2Pipeline` support in `diffusers>=0.43.0` and zero gating. The catalog retains `OpenMOSS-Team/MOSS-Image-SFT` (strongest native uncensored anatomy without LoRAs), `Tongyi-MAI/Z-Image-Turbo` (fast 8-step photorealism), `diffusers/FLUX.2-dev-bnb-4bit`, `lodestones/Chroma1-HD`, `black-forest-labs/FLUX.2-klein-4B`, and `diffusers/FLUX.1-dev-bnb-4bit`.
- **Evaluated & Rejected Image Candidates**:
  - `MiniMaxAI/MiniMax-H3-Image`: Although open-weights (`gated=False`), its active BF16 weight footprint is ~135 GB (33.1B DiT + 66.7 GB external `MiniMaxAI/MiniMax-H3` text encoder + VAE), `MiniMaxH3ImagePipeline` is absent from PyPI `diffusers 0.43.0`, and `r/StableDiffusion` testing reports weak NSFW anatomical training.
  - `FLUX.1-Krea-dev`: Superseded by `Krea-2-Turbo`; `r/StableDiffusion` feedback confirms its base checkpoint is heavily sanitized/censored and harder to fine-tune compared to Krea 2 + TextFusion Refusal-Reduction LoRA.

## Quickstart / Hızlı başlangıç

### Pre-built installers (GitHub Releases)

Download installers from GitHub Releases (built by [`.github/workflows/release.yml`](.github/workflows/release.yml) on `v*` tags and `workflow_dispatch`): `.AppImage` and `.deb` for Linux, `.exe` (NSIS) and `.msi` for Windows.

Türkçe: GitHub Releases sayfasından Linux için `.AppImage`/`.deb`, Windows için `.exe`/`.msi` kurulum paketlerini doğrudan indirebilirsiniz.

### Linux and macOS

```bash
# 1. Check dependencies, install uv/google-colab-cli if missing, and build release binary
./scripts/setup.sh
colab auth login

# 2. Launch the desktop app (runs setup automatically if needed; pass --rebuild to force)
./run.sh

# Optional: build distributable .AppImage and .deb bundles
./scripts/build-linux.sh
```

`scripts/setup.sh` verifies Linux Tauri v2 system libraries (printing Ubuntu, Arch, and Fedora install commands if missing), installs Rust, `uv`, `google-colab-cli`, and `bun`/`npm` when absent, builds `ui/dist`, and compiles `src-tauri/target/release/colab-dashboard` with `--features custom-protocol`.

### Windows

```powershell
# 1. Check Rust, MSVC/WebView2, Bun/npm, colab/WSL2 and build release .exe
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

# 2. Launch the desktop app (double-click run.bat or run in terminal; supports --rebuild)
run.bat

# Optional: build distributable .exe (NSIS) and .msi installers
powershell -ExecutionPolicy Bypass -File scripts\build-windows.ps1
```

Windows and WSL2 note: `google-colab-cli` targets Linux and macOS. If no native `colab` binary is on `PATH`, Colab Dashboard falls back to `wsl colab` (converting Windows paths to `/mnt/<drive>/...` and forwarding SSH tunnels through WSL). Install and log in once inside WSL2:

```powershell
wsl bash -lc "pip install google-colab-cli && colab auth login"
```

Türkçe: Windows'ta yerel `colab` bulunamazsa uygulama otomatik olarak WSL2 içindeki `wsl colab` komutunu kullanır; yukarıdaki komutla WSL2 içinde tek seferlik kurulum ve giriş yapmanız yeterlidir.

### Browser integration view

Colab Dashboard includes a separate browser-compatible status and model-catalog view. It calls the
existing Rust HTTP API directly and does not load Tauri APIs or modify the desktop application's
command bridge.

```bash
cd ui && bun run dev:integration
```

Open `http://127.0.0.1:5174/integration.html`, start Colab Dashboard, then enter the API URL and
the key configured in Settings. The key is held in page memory only. For a production build, serve
`ui/dist/integration.html` and its generated assets from a trusted local origin. The browser may
require permission to connect from that origin to loopback. See
[`docs/external-api.md`](docs/external-api.md) for the HTTP contract and deployment guidance.

### GPU panel as an MCP App

The MCP server also serves the GPU panel as an MCP App: the read-only `colab_gpu_panel` tool and a
`ui://colab-dashboard/gpu-panel` HTML resource. Hosts that support MCP Apps, such as T3 Code, render
the panel in a sandboxed frame under the tool call, with GPU status, VRAM, service health and the
model catalog. The app receives tool results only, so the API key stays inside the MCP server. See
[`docs/mcp-app.md`](docs/mcp-app.md) for the contract and setup, and
[`docs/chatgpt-integration.md`](docs/chatgpt-integration.md) for what a ChatGPT integration can and
cannot do.

### Development mode

```bash
cd ui && bun install && cd ..   # or: npm install
cd src-tauri && cargo tauri dev
```

## OpenAI & Anthropic Router API examples

Default local gateway endpoints (on configurable `api_port`, default `8765`):

- OpenAI-compatible router (Codex / OpenAI SDKs): `http://127.0.0.1:8765/openai/v1` (with `/v1` backwards-compatible alias)
- Anthropic-compatible router (Claude Code): `http://127.0.0.1:8765/anthropic` (`POST /anthropic/v1/messages`)

Include `-H "Authorization: Bearer <your-key>"` or `-H "x-api-key: <your-key>"` when local API key auth is enabled in Settings. Service boot and model-load status is exposed at `GET http://127.0.0.1:8765/openai/v1/services/status`.

### Chat and vision (`qwen_vl`)

```bash
curl http://127.0.0.1:8765/openai/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <your-key>" \
  -d '{
    "model": "huihui-qwen38-27b-abliterated",
    "messages": [
      {"role": "user", "content": "Merhaba, kendini kısaca tanıtır mısın?"}
    ],
    "stream": false
  }'
```

### Anthropic Messages API / Claude Code (`qwen_vl`)

```bash
curl http://127.0.0.1:8765/anthropic/v1/messages \
  -H "Content-Type: application/json" \
  -H "x-api-key: <your-key>" \
  -H "anthropic-version: 2023-06-01" \
  -d '{
    "model": "huihui-qwen38-27b-abliterated",
    "max_tokens": 512,
    "messages": [
      {"role": "user", "content": "Explain Tauri v2 in one sentence."}
    ]
  }'
```

### Image generation (`flux`)

```bash
curl http://127.0.0.1:8765/openai/v1/images/generations \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <your-key>" \
  -d '{
    "model": "krea-2-turbo-uncensored",
    "prompt": "Night street in Istanbul with neon reflections in rain, 35mm photography",
    "size": "1024x1024",
    "steps": 8,
    "seed": 42
  }'
```

### Turkish TTS (`tts_tr`)

```bash
curl http://127.0.0.1:8765/openai/v1/audio/speech \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <your-key>" \
  -d '{
    "model": "chatterbox-multilingual-tr",
    "input": "Merhaba, Colab Dashboard üzerinden Türkçe ses sentezliyorum.",
    "response_format": "wav"
  }' --output output_tr.wav
```

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8765/openai/v1", api_key="<your-key>")
resp = client.chat.completions.create(
    model="huihui-qwen38-27b-abliterated",
    messages=[{"role": "user", "content": "Explain Tauri v2 in one sentence."}],
)
print(resp.choices[0].message.content)
```

## Testing (Test Impact Analysis)

To avoid re-running every Rust, frontend, worker, and E2E suite on small edits, use the Test Impact Analysis (TIA) runner (`scripts/test-tia.sh` / `scripts/tia.py`):

```bash
# Run only tests impacted by uncommitted git changes (diff vs HEAD + untracked files)
./scripts/test-tia.sh

# Preview selected commands without executing them
./scripts/test-tia.sh --dry-run

# Diff against a specific git ref or branch
./scripts/test-tia.sh --base main

# Target explicit files (works with or without a .git directory)
./scripts/test-tia.sh --files src-tauri/src/anthropic.rs ui/src/components/TopBar.tsx

# Fast inner loop skipping E2E tests (impacted E2E specs are still reported in --dry-run / --json)
./scripts/test-tia.sh --skip-e2e

# Force the full test suite or emit machine-readable JSON
./scripts/test-tia.sh --all
./scripts/test-tia.sh --dry-run --json
```

### Flags and mapping behavior

- `--dry-run`: Print selected commands and exit `0` without running tests.
- `--all`: Force the full test suite (`cargo test`, `colab-workers/tests`, `scripts/tests/test_tia.py`, `tsc --noEmit`, `tour:sha --check`, `vitest run`, and `e2e/tests`).
- `--base <ref>`: Compare working tree changes against `<ref>` plus untracked files.
- `--files <paths...>`: Override git discovery with explicit repository-relative paths.
- `--json`: Output structured JSON containing `mode`, `reason`, `changed_files`, `impacted_e2e_files`, and planned `commands`.
- `--skip-e2e`: Skip executing E2E `pytest` commands while keeping unit/integration checks active.

Mapping rules:
- **Rust (`src-tauri/src/*.rs`)**: Runs targeted `cargo test --manifest-path src-tauri/Cargo.toml -- <filters...>` (mapping `anthropic.rs` to `api::tests` and expanding transitive dependents; falls back to full `cargo test` when 5+ modules or `lib.rs`/`main.rs` change).
- **Frontend (`ui/src/**`)**: Runs `bunx tsc --noEmit`, `bunx vitest related <paths...> --run`, and `bun run tour:sha --check` when `ui/src/tour/` or `ui/scripts/compute-tour-sha.mjs` changes.
- **Colab workers (`colab-workers/**`)**: Runs targeted `pytest` with `-B -p no:cacheprovider` (and maps `models_catalog.json` to `test_qwen_vl_server.py`, Rust `config::tests`, and catalog/hygiene E2E specs).
- **E2E (`e2e/tests/**`)**: Selects impacted Tier 1/Tier 2 feature suites for changed backend/UI/worker modules (rebuild `ui/dist` and `src-tauri` release binary before running E2E against Rust/UI changes).
- **Fallbacks**: Edits to shared build/test infrastructure (`Cargo.toml`, `ui/package.json`, `e2e/conftest.py`, `e2e/harness/**`, `e2e/shims/**`, `scripts/tia.py`) or running without `.git` (and without `--files`) fall back to the full suite; docs-only changes (`*.md` outside `e2e/`) exit `0` with no code tests.

## License

MIT License. Individual Hugging Face model weights remain subject to their respective model licenses.
