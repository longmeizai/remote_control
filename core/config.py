# -*- coding: utf-8 -*-
"""配置管理模块（支持版本迁移与本地组件自动探测）"""

import json
import os
import platform
import secrets
import shutil
import string
import sys
from pathlib import Path

CONFIG_SCHEMA_VERSION = 2

DEFAULT_CONFIG = {
    "schema_version": CONFIG_SCHEMA_VERSION,
    "transport_mode": "easytier",  # "easytier" | "tailscale"
    "network_name": "my-remote-lan",
    "network_secret": "",
    "local_virtual_ip": "10.144.144.10",
    "use_dhcp": False,
    "public_peers": [
        "tcp://public.easytier.cn:11010",
    ],
    "easytier_path": "",
    "rustdesk_path": "",
    "tailscale_path": "",
    "api_port": 17890,
    "api_enabled": True,
    "devices": [
        {
            "name": "本机主力电脑 (L2M)",
            "type": "PC",
            "ip": "10.144.144.10",
            "tailscale_ip": "100.75.196.12",
            "port": 21118,
            "password": "",
            "note": "RTX 5060 Ti · SolidWorks/FlClash 已做同卡渲染绑定",
        },
        {
            "name": "我的安卓手机",
            "type": "Android",
            "ip": "10.144.144.20",
            "tailscale_ip": "",
            "port": 21118,
            "password": "",
            "note": "开启无障碍权限即可免Root被控",
        },
    ],
}


def get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def generate_secret(length: int = 16) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def detect_binary(name: str, extra_candidates: list[str]) -> str:
    found = shutil.which(name)
    if found:
        return found
    for candidate in extra_candidates:
        expanded = os.path.expandvars(os.path.expanduser(candidate))
        if os.path.isfile(expanded):
            return expanded
    return ""


def detect_rustdesk_path() -> str:
    app_dir = get_app_dir()
    if platform.system() == "Windows":
        return detect_binary(
            "rustdesk.exe",
            [
                r"%ProgramFiles%\RustDesk\rustdesk.exe",
                r"%ProgramFiles(x86)%\RustDesk\rustdesk.exe",
                r"%LocalAppData%\Programs\RustDesk\rustdesk.exe",
                str(app_dir / "bin" / "rustdesk" / "rustdesk.exe"),
                str(app_dir / "bin" / "rustdesk-1.5.5-x86_64.exe"),
                str(app_dir / "bin" / "rustdesk.exe"),
            ],
        )
    return detect_binary("rustdesk", ["/usr/bin/rustdesk", "/Applications/RustDesk.app/Contents/MacOS/RustDesk"])


def detect_easytier_path() -> str:
    app_dir = get_app_dir()
    if platform.system() == "Windows":
        return detect_binary(
            "easytier-core.exe",
            [
                str(app_dir / "bin" / "easytier-core.exe"),
                str(app_dir / "easytier-core.exe"),
                r"%ProgramFiles%\EasyTier\easytier-core.exe",
            ],
        )
    return detect_binary("easytier-core", [str(app_dir / "bin" / "easytier-core"), "/usr/local/bin/easytier-core"])


def detect_tailscale_path() -> str:
    if platform.system() == "Windows":
        return detect_binary(
            "tailscale.exe",
            [
                r"%ProgramFiles%\Tailscale\tailscale.exe",
                r"D:\Tailscale\tailscale.exe",
            ],
        )
    return detect_binary("tailscale", ["/usr/bin/tailscale", "/usr/local/bin/tailscale"])


class ConfigStore:
    def __init__(self, path: Path | None = None):
        self.path = path or (get_app_dir() / "config.json")
        self.data = self._load()

    def _load(self) -> dict:
        if self.path.exists():
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                merged = dict(DEFAULT_CONFIG)
                merged.update(loaded)
                merged["schema_version"] = CONFIG_SCHEMA_VERSION
                if not merged.get("rustdesk_path"):
                    merged["rustdesk_path"] = detect_rustdesk_path()
                if not merged.get("easytier_path"):
                    merged["easytier_path"] = detect_easytier_path()
                if not merged.get("tailscale_path"):
                    merged["tailscale_path"] = detect_tailscale_path()
                return merged
            except Exception:
                pass
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        cfg["network_secret"] = generate_secret(16)
        cfg["rustdesk_path"] = detect_rustdesk_path()
        cfg["easytier_path"] = detect_easytier_path()
        cfg["tailscale_path"] = detect_tailscale_path()
        self.save(cfg)
        return cfg

    def save(self, data: dict | None = None) -> None:
        if data is not None:
            self.data = data
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
