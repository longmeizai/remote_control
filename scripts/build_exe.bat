@echo off
chcp 65001 >nul
cd /d "%~dp0\.."
echo === 打包 MyRemoteHub v2.0 为独立 EXE（全部产物保留在 E:\codex\远程控制） ===
where pyinstaller >nul 2>nul
if %errorlevel% neq 0 (
    pip install pyinstaller
)
pyinstaller --noconfirm --onefile --windowed --name "专属远控中心" --workpath "_build" --distpath "_dist" --specpath "_build" --add-data "core;core" my_remote_hub.py
if exist "_dist\专属远控中心.exe" (
    copy /Y "_dist\专属远控中心.exe" "专属远控中心.exe" >nul
    echo ✅ 已生成 %CD%\专属远控中心.exe
)
pause
