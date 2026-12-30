@echo off
title MyRemoteHub Installer
python -c "import tkinter" >nul 2>&1
if %errorlevel%==0 (
    python "%~dp0installer_gui.py"
) else (
    echo [Info] Python not detected, switching to built-in Windows GUI installer...
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install_no_python.ps1"
)
if %errorlevel% neq 0 pause
