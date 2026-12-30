@echo off
chcp 65001 >nul
cd /d "%~dp0"

:: Prefer Zero-UAC elevated Scheduled Task if already registered
schtasks /query /tn "MyRemoteHub_AutoStart" >nul 2>&1
if %errorlevel%==0 (
    :: If already running, touching flag brings up the window immediately without UAC
    pythonw.exe "%~dp0my_remote_hub.py" --wake-or-task
    exit /b 0
)

:: Fallback: launch elevated directly so it can manage RustDesk service & junction
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "Start-Process pythonw.exe -Verb RunAs -ArgumentList '\"%~dp0my_remote_hub.py\"' -WorkingDirectory '%~dp0'"
