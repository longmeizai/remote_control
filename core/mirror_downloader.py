# -*- coding: utf-8 -*-
"""
智能 GitHub 镜像测速与缺失依赖自动下载引擎 (MirrorDownloader)
功能:
  1. 并行测速直连 GitHub 与多个国内加速镜像，自动选出延迟最低、可用的线路
  2. 一键体检并自动补齐缺失组件 (RustDesk 1.5.5 / EasyTier v2.7.2 / usbmmidd_v2 虚拟屏 / 安卓 APK / Tailscale 安装包)
  3. 检查 GitHub 仓库最新版本 (VERSION.txt)
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import os
from pathlib import Path
import shutil
import tempfile
import time
from typing import Callable
import urllib.request
import zipfile

DEFAULT_GITHUB_REPO = "https://github.com/longmeizai/remote_control"
DEFAULT_BRANCH = "main"

MIRROR_PREFIXES: list[tuple[str, str]] = [
    ("GitHub 直连", ""),
    ("gh-proxy.com", "https://gh-proxy.com/"),
    ("ghproxy.net", "https://ghproxy.net/"),
    ("gh-proxy.org", "https://gh-proxy.org/"),
    ("hk.gh-proxy.com", "https://hk.gh-proxy.com/"),
]

DEPENDENCIES: dict[str, dict] = {
    "rustdesk": {
        "label": "RustDesk 1.5.5 核心",
        "check_rel": "bin/rustdesk/rustdesk.exe",
        "url": "https://github.com/rustdesk/rustdesk/releases/download/1.5.5/rustdesk-1.5.5-x86_64.exe",
        "type": "exe_rustdesk",
        "is_github": True,
    },
    "easytier": {
        "label": "EasyTier v2.7.2 穿透核心",
        "check_rel": "bin/easytier-core.exe",
        "url": "https://github.com/EasyTier/EasyTier/releases/download/v2.7.2/easytier-windows-x86_64-v2.7.2.zip",
        "type": "zip_easytier",
        "is_github": True,
    },
    "usbmmidd": {
        "label": "Amyuni 虚拟屏驱动 (usbmmidd_v2)",
        "check_rel": "bin/usbmmidd_v2/usbmmidd_v2/deviceinstaller64.exe",
        "url": "https://www.amyuni.com/downloads/usbmmidd_v2.zip",
        "type": "zip_usbmmidd",
        "is_github": False,
    },
    "apk_rustdesk": {
        "label": "安卓端 RustDesk 1.5.5 APK",
        "check_rel": "android_apks/RustDesk-1.5.5-aarch64.apk",
        "url": "https://github.com/rustdesk/rustdesk/releases/download/1.5.5/rustdesk-1.5.5-aarch64-signed.apk",
        "type": "file",
        "is_github": True,
    },
    "apk_easytier": {
        "label": "安卓端 EasyTier v2.7.2 APK",
        "check_rel": "android_apks/EasyTier-v2.7.2-arm64.apk",
        "url": "https://github.com/EasyTier/EasyTier/releases/download/v2.7.2/easytier-android-v2.7.2-arm64-v8a.apk",
        "type": "file",
        "is_github": True,
    },
}

TAILSCALE_INSTALLER_URL = "https://pkgs.tailscale.com/stable/tailscale-setup-latest.exe"

_cached_best_mirror: tuple[str, str, int] | None = None


def _probe_single_mirror(name: str, prefix: str, probe_url: str, timeout: float = 5.0) -> tuple[str, str, int, str]:
    url = f"{prefix}{probe_url}"
    t0 = time.perf_counter()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MyRemoteHub/3.1"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(64).decode("utf-8", errors="ignore").strip()
            if resp.status == 200 and body and body[0].isdigit():
                ms = int((time.perf_counter() - t0) * 1000)
                return name, prefix, ms, body
    except Exception:
        pass
    return name, prefix, -1, ""


def select_best_mirror(repo_url: str = DEFAULT_GITHUB_REPO, force: bool = False) -> tuple[str, str, int, str]:
    """
    并行测速所有 GitHub 线路，返回 (name, prefix, latency_ms, remote_version)。
    失败时返回 ("", "", -1, "")。
    """
    global _cached_best_mirror
    clean = repo_url.strip().rstrip("/")
    if clean.endswith(".git"):
        clean = clean[:-4]
    parts = clean.split("/")
    owner_repo = "/".join(parts[-2:]) if len(parts) >= 2 else "longmeizai/remote_control"
    probe_url = f"https://raw.githubusercontent.com/{owner_repo}/{DEFAULT_BRANCH}/VERSION.txt"

    results: list[tuple[str, str, int, str]] = []
    with ThreadPoolExecutor(max_workers=len(MIRROR_PREFIXES)) as pool:
        futs = [pool.submit(_probe_single_mirror, n, p, probe_url) for n, p in MIRROR_PREFIXES]
        for fut in as_completed(futs):
            res = fut.result()
            if res[2] >= 0:
                results.append(res)

    if not results:
        return "", "", -1, ""
    results.sort(key=lambda x: x[2])
    best = results[0]
    _cached_best_mirror = (best[0], best[1], best[2])
    return best


def get_dependency_status(project_dir: Path, tailscale_exe: str = r"C:\Program Files\Tailscale\tailscale.exe") -> dict[str, dict]:
    status: dict[str, dict] = {}
    for key, meta in DEPENDENCIES.items():
        p = project_dir / meta["check_rel"]
        ok = p.is_file()
        if key == "usbmmidd" and not ok:
            # 兼容不同解压层级
            found = list((project_dir / "bin" / "usbmmidd_v2").rglob("deviceinstaller64.exe")) if (project_dir / "bin" / "usbmmidd_v2").exists() else []
            ok = bool(found)
        status[key] = {**meta, "installed": ok, "path": str(p)}
    status["tailscale"] = {
        "label": "Tailscale 异地组网客户端",
        "installed": os.path.isfile(tailscale_exe),
        "path": tailscale_exe,
        "url": TAILSCALE_INSTALLER_URL,
        "type": "tailscale_installer",
        "is_github": False,
    }
    return status


def _download_with_mirrors(url: str, dst_path: Path, is_github: bool, on_log: Callable[[str], None]) -> bool:
    prefixes = [""]
    if is_github:
        ordered = []
        if _cached_best_mirror:
            ordered.append((_cached_best_mirror[0], _cached_best_mirror[1]))
        for n, p in MIRROR_PREFIXES:
            if (n, p) not in ordered:
                ordered.append((n, p))
        urls = [(n, f"{p}{url}") for n, p in ordered]
    else:
        urls = [("官方直连", url)]

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    for label, full_url in urls:
        on_log(f"  [下载] 尝试线路 ({label}): {full_url}\n")
        try:
            req = urllib.request.Request(full_url, headers={"User-Agent": "MyRemoteHub/3.1"})
            with urllib.request.urlopen(req, timeout=30) as resp, open(dst_path, "wb") as out:
                shutil.copyfileobj(resp, out)
            if dst_path.exists() and dst_path.stat().st_size > 1024:
                on_log(f"  [OK] 下载完成 ({dst_path.stat().st_size / 1024 / 1024:.2f} MB)\n")
                return True
        except Exception as e:
            on_log(f"  [跳过] {label} 失败: {e}\n")
    return False


def download_missing_dependencies(
    project_dir: Path,
    keys: list[str] | None = None,
    on_log: Callable[[str], None] | None = None,
) -> tuple[int, int]:
    """自动测速最优镜像并下载补齐缺失组件，返回 (成功数, 失败数)。"""
    log = on_log or (lambda _m: None)
    status = get_dependency_status(project_dir)
    targets = keys or [k for k, v in status.items() if not v["installed"] and k != "tailscale"]
    if not targets:
        log("[依赖] 所有核心组件均已就绪，无需下载。\n")
        return 0, 0

    best_name, _, best_ms, _ = select_best_mirror()
    if best_name:
        log(f"[镜像] 已自动选出最快 GitHub 线路: {best_name} ({best_ms} ms)\n")

    ok_cnt, fail_cnt = 0, 0
    with tempfile.TemporaryDirectory(prefix="myremotehub_dl_") as tmp_s:
        tmp = Path(tmp_s)
        for key in targets:
            meta = DEPENDENCIES.get(key)
            if not meta:
                continue
            log(f"[组件] 正在补齐: {meta['label']}...\n")
            dl_file = tmp / Path(meta["url"]).name
            if not _download_with_mirrors(meta["url"], dl_file, meta["is_github"], log):
                fail_cnt += 1
                continue

            kind = meta["type"]
            try:
                if kind == "file":
                    dst = project_dir / meta["check_rel"]
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(dl_file, dst)
                elif kind == "exe_rustdesk":
                    dst = project_dir / "bin" / "rustdesk-1.5.5-x86_64.exe"
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(dl_file, dst)
                    (project_dir / "bin" / "rustdesk").mkdir(parents=True, exist_ok=True)
                    if not (project_dir / "bin" / "rustdesk" / "rustdesk.exe").exists():
                        shutil.copy2(dl_file, project_dir / "bin" / "rustdesk" / "rustdesk.exe")
                elif kind == "zip_easytier":
                    ex_dir = tmp / "et"
                    with zipfile.ZipFile(dl_file) as zf:
                        zf.extractall(ex_dir)
                    for fname in ("easytier-core.exe", "easytier-cli.exe", "wintun.dll", "Packet.dll", "WinDivert64.sys"):
                        hits = list(ex_dir.rglob(fname))
                        if hits:
                            (project_dir / "bin").mkdir(parents=True, exist_ok=True)
                            shutil.copy2(hits[0], project_dir / "bin" / fname)
                elif kind == "zip_usbmmidd":
                    dst_dir = project_dir / "bin" / "usbmmidd_v2"
                    dst_dir.mkdir(parents=True, exist_ok=True)
                    with zipfile.ZipFile(dl_file) as zf:
                        zf.extractall(dst_dir)
                ok_cnt += 1
                log(f"[OK] {meta['label']} 已部署到位。\n")
            except Exception as e:
                fail_cnt += 1
                log(f"[ERR] 解压/部署 {meta['label']} 失败: {e}\n")

    return ok_cnt, fail_cnt
