$ErrorActionPreference = "Stop"

$RootDir  = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$UiDir    = Join-Path $RootDir "ui"
$TauriDir = Join-Path $RootDir "src-tauri"

function Write-Info($msg) { Write-Host "[setup] $msg" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "[ok]    $msg" -ForegroundColor Green }
function Write-Warn($msg) { Write-Host "[warn]  $msg" -ForegroundColor Yellow }

Write-Info "Colab Dashboard - Windows one-command setup"
Write-Info "Project root: $RootDir"

# 1. Check Rust toolchain
if (-not (Get-Command cargo -ErrorAction SilentlyContinue) -or -not (Get-Command rustc -ErrorAction SilentlyContinue)) {
    Write-Host "[error] Rust toolchain (cargo/rustc) not found." -ForegroundColor Red
    Write-Host "Install Rust from https://rustup.rs/ (requires Visual Studio C++ Build Tools), then re-run scripts\setup.ps1."
    exit 1
}
Write-Ok "Rust: $(rustc --version)"

# 2. Check MSVC linker / WebView2
$hasLink = Get-Command cl.exe -ErrorAction SilentlyContinue
if (-not $hasLink) {
    $vsWhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    if (Test-Path $vsWhere) {
        Write-Ok "Visual Studio Build Tools detected."
    } else {
        Write-Warn "Visual Studio C++ Build Tools not detected on PATH. If cargo build fails with a linker error, install 'Desktop development with C++' from https://visualstudio.microsoft.com/visual-cpp-build-tools/."
    }
}

$wv2Key1 = "HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
$wv2Key2 = "HKCU:\Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
if ((Test-Path $wv2Key1) -or (Test-Path $wv2Key2)) {
    Write-Ok "Microsoft Edge WebView2 Runtime detected."
} else {
    Write-Warn "WebView2 Runtime not detected. Download Evergreen Bootstrapper from https://developer.microsoft.com/en-us/microsoft-edge/webview2/ if the app window fails to open."
}

# 3. Check JS runtime (bun preferred, npm fallback)
$jsPm = $null
if (Get-Command bun -ErrorAction SilentlyContinue) {
    $jsPm = "bun"
    Write-Ok "bun: $(bun --version)"
} elseif (Get-Command npm -ErrorAction SilentlyContinue) {
    $jsPm = "npm"
    Write-Ok "npm: $(npm --version)"
} else {
    Write-Host "[error] Neither bun nor Node.js (npm) was found." -ForegroundColor Red
    Write-Host "Install Bun (irm bun.sh/install.ps1 | iex) or Node.js LTS (https://nodejs.org/), then re-run."
    exit 1
}

# 4. Check colab CLI (native or WSL2 fallback)
if (Get-Command colab -ErrorAction SilentlyContinue) {
    Write-Ok "Native colab CLI detected: $(colab version 2>$null)"
} elseif (Get-Command wsl -ErrorAction SilentlyContinue) {
    $wslCheck = wsl sh -lc "command -v colab" 2>$null
    if ($LASTEXITCODE -eq 0 -and $wslCheck) {
        Write-Ok "WSL2 colab CLI detected ($wslCheck). Colab Dashboard will automatically invoke 'wsl colab'."
    } else {
        Write-Warn "google-colab-cli is not installed in WSL2 yet. Run inside WSL2:"
        Write-Host "  wsl bash -lc 'curl -LsSf https://astral.sh/uv/install.sh | sh && ~/.local/bin/uv tool install google-colab-cli'" -ForegroundColor Gray
    }
} else {
    Write-Warn "Neither native 'colab' nor WSL2 was found. Because google-colab-cli targets Linux/macOS, install WSL2 (wsl --install) and install google-colab-cli inside WSL2."
}

# 5. Install UI dependencies and build ui/dist
Write-Info "Installing UI dependencies with $jsPm..."
Push-Location $UiDir
try {
    if ($jsPm -eq "bun") {
        bun install
        Write-Info "Building frontend (ui/dist)..."
        bun run build
    } else {
        npm install
        Write-Info "Building frontend (ui/dist)..."
        npm run build
    }
} finally {
    Pop-Location
}
Write-Ok "Frontend built at $UiDir\dist"

# 6. Build release .exe with embedded frontend assets (custom-protocol)
Write-Info "Building Windows release binary with embedded UI (this may take a few minutes on the first run)..."
Push-Location $TauriDir
try {
    cargo build --release --features custom-protocol
} finally {
    Pop-Location
}

$exePath = Join-Path $TauriDir "target\release\colab-dashboard.exe"
Write-Ok "Release binary ready: $exePath"
Write-Host ""
Write-Ok "Setup complete! Launch the app anytime with: .\run.bat"
