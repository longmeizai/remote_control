#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MyRemoteHub v3.0 双包构建脚本
一次性生成：
  1. 完整安装包 (MyRemoteHub_全平台一键安装包_v3.0.zip) -> 给全新电脑开箱即用
  2. 轻量热更新补丁 (MyRemoteHub_轻量热更新补丁_v3.0.zip) -> 仅几十KB，给已装旧版的电脑 SHA256 增量升级，绝不覆盖 config.json 和大体积二进制
"""

import json
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
VER = (BASE / "VERSION.txt").read_text(encoding="utf-8").strip() if (BASE / "VERSION.txt").exists() else "3.0.0"
SHORT_VER = "v" + ".".join(VER.split(".")[:2])


def sync_config():
    cpath = BASE / "config.json"
    if cpath.exists():
        d = json.loads(cpath.read_text(encoding="utf-8"))
        d["rustdesk_path"] = str(BASE / "bin" / "rustdesk" / "rustdesk.exe")
        d.setdefault("permanent_password", "Long.55555")
        cpath.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_items(zf: zipfile.ZipFile, items: list[str], prefix: str):
    count = 0
    for rel in items:
        p = BASE / rel
        if not p.exists():
            print(f"[SKIP MISSING] {rel}")
            continue
        if p.is_file():
            zf.write(p, arcname=f"{prefix}/{rel}")
            count += 1
        else:
            for f in p.rglob("*"):
                if not f.is_file():
                    continue
                if "__pycache__" in f.parts or f.suffix.lower() in (".zip", ".pyc", ".bak", ".log"):
                    continue
                # Skip accidental nested bin/rustdesk/RustDesk folder if present
                rel_posix = f.relative_to(BASE).as_posix()
                if rel_posix.startswith("bin/rustdesk/RustDesk/"):
                    continue
                zf.write(f, arcname=f"{prefix}/{rel_posix}")
                count += 1
    return count


def build_zips() -> tuple[Path, Path]:
    out_dir = BASE / "发布包"
    out_dir.mkdir(exist_ok=True)

    code_items = [
        "VERSION.txt",
        ".gitignore",
        "启动专属远控中心.bat",
        "一键升级本机_Update.bat",
        "安装向导_Install.bat",
        "一键彻底卸载_Uninstall.bat",
        "开启虚拟屏.bat",
        "关闭虚拟屏.bat",
        "切换虚拟屏_开关.bat",
        "使用与故障排查说明书.md",
        "README_验收与二次开发手册.md",
        "installer_gui.py",
        "my_remote_hub.py",
        "core",
        "scripts",
        "docs",
    ]

    full_items = code_items + [
        "config.json",
        "android_apks",
        "bin/easytier-core.exe",
        "bin/easytier-cli.exe",
        "bin/wintun.dll",
        "bin/Packet.dll",
        "bin/WinDivert64.sys",
        "bin/rustdesk",
        "bin/usbmmidd_v2",
    ]

    full_zip = out_dir / f"MyRemoteHub_全平台一键安装包_{SHORT_VER}.zip"
    patch_zip = out_dir / f"MyRemoteHub_轻量热更新补丁_{SHORT_VER}.zip"

    with zipfile.ZipFile(full_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        n_full = _write_items(zf, full_items, f"MyRemoteHub_{SHORT_VER}")

    with zipfile.ZipFile(patch_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        n_patch = _write_items(zf, code_items, f"MyRemoteHub_Patch_{SHORT_VER}")

    print(f"FULL_PACK_OK : {full_zip} ({full_zip.stat().st_size / 1024 / 1024:.2f} MB, {n_full} files)")
    print(f"PATCH_PACK_OK: {patch_zip} ({patch_zip.stat().st_size / 1024:.1f} KB, {n_patch} files)")
    return full_zip, patch_zip


if __name__ == "__main__":
    sync_config()
    build_zips()
