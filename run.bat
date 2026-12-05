@echo off
setlocal enabledelayedexpansion

set "ROOT_DIR=%~dp0"
set "BIN_PATH=%ROOT_DIR%src-tauri\target\release\colab-dashboard.exe"
set "UI_DIST=%ROOT_DIR%ui\dist"

if /I "%~1"=="--rebuild" goto :build
if not exist "%BIN_PATH%" goto :build
if not exist "%UI_DIST%" goto :build
goto :launch

:build
echo [run] Building Colab Dashboard via scripts\setup.ps1...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT_DIR%scripts\setup.ps1"
if errorlevel 1 (
    echo [error] Setup/build failed.
    pause
    exit /b 1
)

:launch
echo [run] Launching Colab Dashboard...
start "" "%BIN_PATH%"
endlocal
