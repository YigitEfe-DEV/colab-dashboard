$ErrorActionPreference = "Stop"

$RootDir  = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$UiDir    = Join-Path $RootDir "ui"
$TauriDir = Join-Path $RootDir "src-tauri"

function Write-Info($msg) { Write-Host "[build-windows] $msg" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "[ok]            $msg" -ForegroundColor Green }

$useBun = [bool](Get-Command bun -ErrorAction SilentlyContinue)
$useNpx = [bool](Get-Command npx -ErrorAction SilentlyContinue)
if (-not $useBun -and -not $useNpx) {
    Write-Host "[error] Neither bun nor npm/npx was found. Run scripts\setup.ps1 first." -ForegroundColor Red
    exit 1
}

Write-Info "Building frontend (ui/dist)..."
Push-Location $UiDir
try {
    if ($useBun) {
        bun install
        bun run build
    } else {
        npm install
        npm run build
    }
} finally {
    Pop-Location
}

Write-Info "Bundling Windows installers (.exe NSIS / .msi) via @tauri-apps/cli..."
Push-Location $RootDir
try {
    if ($useBun) {
        bunx @tauri-apps/cli@2 build --bundles nsis,msi
    } else {
        npx --yes @tauri-apps/cli@2 build --bundles nsis,msi
    }
} finally {
    Pop-Location
}

$bundleDir = Join-Path $TauriDir "target\release\bundle"
Write-Ok "Windows installers created under: $bundleDir"
if (Test-Path $bundleDir) {
    Get-ChildItem -Path $bundleDir -Recurse -Include *.exe,*.msi | ForEach-Object { Write-Host "  $($_.FullName)" }
}
