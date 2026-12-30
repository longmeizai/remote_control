# -*- coding: utf-8 -*-
"""
图形渲染与代理共存守卫 (RenderGuard)
专门解决:
  1. 双显卡机器 (如 Intel UHD 770 + NVIDIA RTX 5060 Ti) 远控 SolidWorks / FlClash 黑屏或白屏不渲染
  2. FlClash / Clash Verge 管理员权限 TUN 窗口被 Windows UIPI 拦截导致看不见或点不动
  3. 代理软件 (FlClash / Clash Verge) 与 EasyTier / Tailscale 路由及 DNS 冲突
  4. 实时截屏活性检测，验证当前桌面渲染帧非纯黑/纯白
"""

import glob
import os
import platform
import subprocess
from pathlib import Path

from core.remote_engine import RustDeskEngine

if platform.system() == "Windows":
    import ctypes
    import winreg


def list_gpus() -> list[str]:
    if platform.system() != "Windows":
        return []
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController).Name"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=5,
        )
        return [line.strip() for line in res.stdout.splitlines() if line.strip()]
    except Exception:
        return []


def find_target_apps(extra_rustdesk_path: str = "") -> dict[str, str]:
    """自动发现本机 SolidWorks、FlClash、Clash Verge、RustDesk 可执行文件"""
    found: dict[str, str] = {}
    search_map = {
        "RustDesk": [
            extra_rustdesk_path,
            r"C:\Program Files\RustDesk\rustdesk.exe",
            str(Path(__file__).resolve().parent.parent / "bin" / "rustdesk-1.5.5-x86_64.exe"),
        ],
        "SolidWorks": [
            r"D:\sw 2025\SOLIDWORKS\SLDWORKS.exe",
            r"D:\sw 2025\**\SLDWORKS.exe",
            r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\SLDWORKS.exe",
        ],
        "FlClash": [
            r"C:\Program Files\FlClash\FlClash.exe",
            os.path.expandvars(r"%LocalAppData%\Programs\FlClash\FlClash.exe"),
            r"D:\FlClash\FlClash.exe",
        ],
        "ClashVerge": [
            r"C:\Program Files\Clash Verge\clash-verge.exe",
            os.path.expandvars(r"%LocalAppData%\Programs\Clash Verge\clash-verge.exe"),
            r"D:\Clash Verge\clash-verge.exe",
        ],
    }
    for name, patterns in search_map.items():
        for pat in patterns:
            if not pat:
                continue
            if "*" in pat:
                matches = glob.glob(pat, recursive=True)
                if matches:
                    found[name] = matches[0]
                    break
            elif os.path.isfile(pat):
                found[name] = pat
                break
    return found


def apply_unified_gpu_binding(app_paths: dict[str, str]) -> list[str]:
    """
    将 RustDesk、SolidWorks、FlClash、Clash Verge 统一绑定至高性能独显 (GpuPreference=2;)
    写入用户级注册表 HKCU\\Software\\Microsoft\\DirectX\\UserGpuPreferences（无需管理员权限且可逆）
    """
    if platform.system() != "Windows":
        return []
    key_path = r"Software\Microsoft\DirectX\UserGpuPreferences"
    applied = []
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        for name, exe_path in app_paths.items():
            if exe_path and os.path.isfile(exe_path):
                norm = os.path.normpath(exe_path)
                winreg.SetValueEx(key, norm, 0, winreg.REG_SZ, "GpuPreference=2;")
                applied.append(f"{name} -> 高性能独显 ({norm})")
    return applied


def capture_screen_health_check() -> dict:
    """
    快速抓取主屏幕中心采样像素，验证当前 Windows 渲染管线是否活跃（非纯黑/纯白无头死帧）
    """
    if platform.system() != "Windows":
        return {"ok": True, "detail": "非 Windows 环境，跳过 GDI 像素采样"}
    try:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        w = user32.GetSystemMetrics(0)
        h = user32.GetSystemMetrics(1)
        hdc = user32.GetDC(0)
        colors = set()
        for rx in (0.2, 0.35, 0.5, 0.65, 0.8):
            for ry in (0.2, 0.35, 0.5, 0.65, 0.8):
                c = gdi32.GetPixel(hdc, int(w * rx), int(h * ry))
                if c != -1:
                    colors.add(int(c))
        user32.ReleaseDC(0, hdc)
        is_alive = len(colors) > 1 or (len(colors) == 1 and next(iter(colors)) not in (0, 0xFFFFFF))
        return {
            "ok": is_alive,
            "resolution": f"{w}x{h}",
            "unique_samples": len(colors),
            "detail": f"主屏 {w}x{h}，采样到 {len(colors)} 种不同像素色值，渲染管线活跃" if is_alive else "警告：采样到纯黑/纯白帧，请开启虚拟显示器或唤醒显示器！",
        }
    except Exception as e:
        return {"ok": False, "detail": f"渲染采样失败: {e}"}


def run_full_diagnosis(rustdesk_path: str = "") -> dict:
    gpus = list_gpus()
    apps = find_target_apps(rustdesk_path)
    rd_service = RustDeskEngine.check_windows_service()
    has_vdd = any(k in " ".join(gpus).lower() for k in ("idd", "virtual", "parsec", "oray"))
    screen_check = capture_screen_health_check()
    return {
        "gpus": gpus,
        "dual_gpu_detected": len([g for g in gpus if "idd" not in g.lower() and "virtual" not in g.lower()]) >= 2,
        "virtual_display_detected": has_vdd,
        "rustdesk_service": rd_service,
        "detected_apps": apps,
        "screen_health": screen_check,
    }

