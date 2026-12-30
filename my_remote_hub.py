#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MyRemoteHub v3.1 - 0服务器版专属远程控制中心 (一体化托盘守护 + 音频跟随 + 智能镜像补齐版)
特性:
  1. 开机免弹窗静默自启到系统托盘，单入口接管全部个人远控组件
  2. 首页融合「环境依赖体检与一键引导」：缺啥自动选最快 GitHub 镜像补齐下载 + 一键在线升级 + 图文说明书入口
  3. 后台 15 秒自愈守护 (Watchdog)：自动看护 0字节联接 / RustDesk 服务 / 21118 端口 / Tailscale 安全模式 (0黑框闪烁)
  4. 音频跟随守护 (AudioFollowGuardian)：连上/断开蓝牙耳机 (如 M47) 稳定 3 秒后自动重连远控，远程声音自动进耳机
  5. 精准生命周期隔离：彻底退出本中心时仅关 RustDesk，绝不影响 ToDesk / 向日葵等其他软件
"""

import ctypes
import os
import platform
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import webbrowser

from core.audio_follow import AudioFollowGuardian, get_default_render_device
from core.config import ConfigStore, generate_secret, get_app_dir
from core.mirror_downloader import (
    DEFAULT_GITHUB_REPO,
    TAILSCALE_INSTALLER_URL,
    download_missing_dependencies,
    get_dependency_status,
    select_best_mirror,
)
from core.plugin_api import LocalControlAPI
from core.remote_engine import RustDeskEngine
from core.render_guard import apply_unified_gpu_binding, find_target_apps, run_full_diagnosis
from core.transport import TRANSPORT_REGISTRY
from core.tray_icon import WinTrayIcon


def _read_local_version() -> str:
    vf = get_app_dir() / "VERSION.txt"
    return vf.read_text(encoding="utf-8").strip() if vf.exists() else "3.1.0"


APP_VERSION = _read_local_version()
APP_TITLE = f"MyRemoteHub v{APP_VERSION} · 专属远程控制中心 (托盘守护 · 音频跟随 · 智能镜像版)"
SHOW_FLAG_PATH = Path(tempfile.gettempdir()) / "myremotehub_show.flag"
MUTEX_NAME = "Global\\MyRemoteHub_v3_SingleInstance_Mutex"

COLORS = {
    "bg": "#0F172A",
    "card": "#1E293B",
    "card_hover": "#273549",
    "border": "#334155",
    "text": "#F8FAFC",
    "muted": "#94A3B8",
    "accent": "#38BDF8",
    "success": "#22C55E",
    "danger": "#EF4444",
    "warning": "#F59E0B",
    "input_bg": "#0B1220",
}


def acquire_single_instance_mutex():
    if platform.system() != "Windows":
        return True
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if kernel32.GetLastError() == 183:
        return None
    return handle


class DeviceDialog(tk.Toplevel):
    def __init__(self, parent, title: str, device: dict | None = None):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=COLORS["bg"])
        self.resizable(False, False)
        self.result = None

        device = device or {
            "name": "",
            "type": "PC",
            "ip": "10.144.144.",
            "tailscale_ip": "",
            "port": 21118,
            "password": "",
            "note": "",
        }
        frame = tk.Frame(self, bg=COLORS["bg"], padx=20, pady=16)
        frame.pack(fill="both", expand=True)

        self.vars = {
            "name": tk.StringVar(value=device.get("name", "")),
            "type": tk.StringVar(value=device.get("type", "PC")),
            "ip": tk.StringVar(value=device.get("ip", "")),
            "tailscale_ip": tk.StringVar(value=device.get("tailscale_ip", "")),
            "port": tk.StringVar(value=str(device.get("port", 21118))),
            "password": tk.StringVar(value=device.get("password", "")),
            "note": tk.StringVar(value=device.get("note", "")),
        }

        tk.Label(frame, text="设备类型", bg=COLORS["bg"], fg=COLORS["muted"], font=("Microsoft YaHei UI", 9)).grid(
            row=0, column=0, sticky="w", pady=(0, 4)
        )
        type_row = tk.Frame(frame, bg=COLORS["bg"])
        type_row.grid(row=1, column=0, sticky="w", pady=(0, 10))
        for val, lbl in [("PC", "💻 电脑 (PC)"), ("Android", "📱 安卓手机")]:
            tk.Radiobutton(
                type_row, text=lbl, variable=self.vars["type"], value=val,
                bg=COLORS["bg"], fg=COLORS["text"], selectcolor=COLORS["card"],
                activebackground=COLORS["bg"], activeforeground=COLORS["accent"],
            ).pack(side="left", padx=(0, 16))

        fields = [
            ("设备名称", "name"),
            ("EasyTier 虚拟 IP (如 10.144.144.x)", "ip"),
            ("Tailscale 虚拟 IP (选填，如 100.x.x.x)", "tailscale_ip"),
            ("RustDesk 端口 (默认 21118)", "port"),
            ("固定密码 (选填，点击连接时自动复制到剪贴板)", "password"),
            ("备注", "note"),
        ]
        row = 2
        for lbl, key in fields:
            tk.Label(frame, text=lbl, bg=COLORS["bg"], fg=COLORS["muted"], font=("Microsoft YaHei UI", 9)).grid(
                row=row, column=0, sticky="w", pady=(0, 3)
            )
            tk.Entry(
                frame, textvariable=self.vars[key], width=42,
                bg=COLORS["input_bg"], fg=COLORS["text"], insertbackground=COLORS["text"],
                relief="flat", highlightthickness=1, highlightbackground=COLORS["border"],
                highlightcolor=COLORS["accent"], font=("Consolas" if "ip" in key or key in ("port", "password") else "Microsoft YaHei UI", 10),
            ).grid(row=row + 1, column=0, sticky="ew", ipady=5, pady=(0, 9))
            row += 2

        btns = tk.Frame(frame, bg=COLORS["bg"])
        btns.grid(row=row, column=0, sticky="e", pady=(6, 0))
        tk.Button(btns, text="取消", command=self.destroy, bg=COLORS["card"], fg=COLORS["text"], relief="flat", padx=14, pady=6).pack(side="left", padx=(0, 8))
        tk.Button(btns, text="保存", command=self._save, bg=COLORS["accent"], fg="#082F49", font=("Microsoft YaHei UI", 9, "bold"), relief="flat", padx=18, pady=6).pack(side="left")

        self.transient(parent)
        self.grab_set()

    def _save(self):
        name = self.vars["name"].get().strip()
        ip = self.vars["ip"].get().strip()
        ts_ip = self.vars["tailscale_ip"].get().strip()
        if not name or (not ip and not ts_ip):
            messagebox.showwarning("信息不完整", "请至少填写设备名称和一个虚拟 IP。", parent=self)
            return
        try:
            port = int(self.vars["port"].get().strip() or "21118")
        except ValueError:
            messagebox.showwarning("端口错误", "端口必须为整数。", parent=self)
            return
        self.result = {
            "name": name,
            "type": self.vars["type"].get(),
            "ip": ip,
            "tailscale_ip": ts_ip,
            "port": port,
            "password": self.vars["password"].get().strip(),
            "note": self.vars["note"].get().strip(),
        }
        self.destroy()


class MyRemoteHubApp(tk.Tk):
    def __init__(self, start_in_tray: bool = False):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1120x760")
        self.minsize(980, 660)
        self.configure(bg=COLORS["bg"])

        self.store = ConfigStore()
        self.store.data.setdefault("permanent_password", "Long.55555")
        self.store.data.setdefault("github_repo", DEFAULT_GITHUB_REPO)
        self.store.data.setdefault("audio_follow_enabled", True)

        self.engine = RustDeskEngine(self.store.data.get("rustdesk_path", ""))
        mode = self.store.data.get("transport_mode", "tailscale")
        self.transport = TRANSPORT_REGISTRY.get(mode, TRANSPORT_REGISTRY["tailscale"])()
        self.online_status: dict[str, bool] = {}

        self._stop_event = threading.Event()
        self._tray_hint_shown = False
        self._guardian_lock = threading.Lock()
        self.tray: WinTrayIcon | None = None
        self.audio_follow: AudioFollowGuardian | None = None

        self._setup_styles()
        self._build_ui()
        self._refresh_device_list()
        self._refresh_android_card()
        self._refresh_deps_table()

        # 启动本地二次开发 HTTP JSON API (仅 127.0.0.1)
        self.api: LocalControlAPI | None = None
        if self.store.data.get("api_enabled", True):
            self.api = LocalControlAPI(
                port=self.store.data.get("api_port", 17890),
                get_status_fn=self._get_api_status,
                get_devices_fn=lambda: self.store.data.get("devices", []),
                connect_fn=lambda ip, port, m: self.engine.connect(ip, port, m),
                diagnose_fn=lambda: run_full_diagnosis(self.store.data.get("rustdesk_path", "")),
            )
            self.api.start()

        if platform.system() == "Windows":
            self._init_tray()
            # 启动音频跟随守护 (解决蓝牙耳机切换无声)
            self.audio_follow = AudioFollowGuardian(
                get_rustdesk_exe=lambda: self.store.data.get("rustdesk_path", ""),
                is_enabled=lambda: bool(self.store.data.get("audio_follow_enabled", True)),
                on_log=lambda m: self.after(0, lambda s=m: self._log(s)),
                on_notify=lambda t, m: self.after(0, lambda tt=t, mm=m: self.tray.notify(tt, mm) if self.tray else None),
            )
            self.audio_follow.start()

        self.protocol("WM_DELETE_WINDOW", self._hide_to_tray)

        # 如果缺失核心组件，默认停留在“启动引导与依赖管理”页；否则切到“设备与多开远控”页
        dep_status = get_dependency_status(get_app_dir(), self.store.data.get("tailscale_path", r"C:\Program Files\Tailscale\tailscale.exe"))
        missing_core = [k for k in ("rustdesk", "easytier", "usbmmidd") if not dep_status[k]["installed"]]
        if not missing_core:
            self.notebook.select(self.tab_devices)

        if start_in_tray:
            self.withdraw()

        # 启动时自动加载所有本套件组件 + 开启 15 秒后台自愈守护 + 静默测速 GitHub 镜像
        threading.Thread(target=self._startup_and_watchdog_loop, daemon=True).start()
        threading.Thread(target=self._probe_mirror_async, daemon=True).start()
        self.after(500, self._poll_show_flag)

    def _init_tray(self):
        menu = [
            ("打开专属远控中心", lambda: self.after(0, self._show_window)),
            ("立即自检修复 RustDesk", lambda: self.after(0, self._manual_heal)),
            ("在线检查更新 (GitHub)", lambda: self.after(0, self._run_online_update)),
            (None, None),
            ("开启虚拟屏 (防熄屏白屏)", lambda: self.after(0, lambda: self._toggle_vdisplay("on"))),
            ("关闭虚拟屏 (恢复物理屏)", lambda: self.after(0, lambda: self._toggle_vdisplay("off"))),
            (None, None),
            ("彻底退出并关闭 RustDesk 远控", lambda: self.after(0, self._full_exit_and_stop_remote)),
        ]
        self.tray = WinTrayIcon(
            tooltip=f"MyRemoteHub v{APP_VERSION} · 守护启动中...",
            menu_items=menu,
            on_activate=lambda: self.after(0, self._show_window),
            icon_exe_path=self.store.data.get("rustdesk_path", ""),
        )
        self.tray.start()

    def _poll_show_flag(self):
        if self._stop_event.is_set():
            return
        try:
            if SHOW_FLAG_PATH.exists():
                SHOW_FLAG_PATH.unlink(missing_ok=True)
                self._show_window()
        except Exception:
            pass
        self.after(500, self._poll_show_flag)

    def _show_window(self):
        self.deiconify()
        self.state("normal")
        self.lift()
        self.focus_force()

    def _hide_to_tray(self):
        if self.tray:
            self.withdraw()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self.tray.notify(
                    "专属远控中心已后台挂载",
                    "RustDesk 远控与音频跟随持续守护中。如需关闭远控，请右键托盘选择「彻底退出并关闭 RustDesk 远控」。",
                )
        else:
            self._full_exit_and_stop_remote()

    def _startup_and_watchdog_loop(self):
        self._run_guardian_once(force_log=True)
        if self.store.data.get("transport_mode") == "easytier" and not self.transport.is_running():
            self.after(0, self._ensure_easytier_started)
        while not self._stop_event.wait(15.0):
            self._run_guardian_once(force_log=False)

    def _ensure_easytier_started(self):
        if self.store.data.get("transport_mode") == "easytier" and not self.transport.is_running():
            self._toggle_transport()

    def _run_guardian_once(self, force_log: bool = False, force_apply_options: bool = False):
        if self._stop_event.is_set():
            return
        with self._guardian_lock:
            ok, logs = RustDeskEngine.ensure_ready(
                project_dir=get_app_dir(),
                permanent_password=self.store.data.get("permanent_password", "Long.55555"),
                transport_mode=self.store.data.get("transport_mode", "tailscale"),
                tailscale_exe=self.store.data.get("tailscale_path", r"C:\Program Files\Tailscale\tailscale.exe"),
                force_apply_options=force_apply_options,
            )
            ip = self.transport.get_local_ip(self.store.data)
            ts_running = (
                RustDeskEngine.check_windows_service("Tailscale") == "Running"
                if self.store.data.get("transport_mode") == "tailscale"
                else self.transport.is_running()
            )
            self.after(0, lambda: self._update_guardian_ui(ok, ts_running, ip, logs if (force_log or not ok or any("[FIX]" in x for x in logs)) else []))

    def _update_guardian_ui(self, rd_ok: bool, net_ok: bool, ip: str, logs: list[str]):
        if rd_ok:
            self.rd_status_label.config(text="● RustDesk 守护中 (21118)", fg=COLORS["success"])
            if self.tray:
                self.tray.update_tooltip(f"MyRemoteHub v{APP_VERSION} · 守护正常 ({ip}:21118)")
        else:
            admin_hint = "" if RustDeskEngine.is_admin() else " (需管理员)"
            self.rd_status_label.config(text=f"● RustDesk 异常{admin_hint}", fg=COLORS["danger"])
            if self.tray:
                self.tray.update_tooltip(f"MyRemoteHub v{APP_VERSION} · 正在尝试自愈{admin_hint}")

        mode = self.store.data.get("transport_mode", "tailscale").upper()
        if net_ok:
            self.net_status_label.config(text=f"● {mode} 在线", fg=COLORS["success"])
            if mode == "EASYTIER":
                self.toggle_net_btn.config(text="停止穿透", bg=COLORS["danger"], fg="#FFFFFF")
        else:
            self.net_status_label.config(text=f"● {mode} 未就绪", fg=COLORS["warning"])
        self.local_ip_label.config(text=f"虚拟IP: {ip}")

        for line in logs:
            self._log(f"[守护] {line}\n")

    def _manual_heal(self):
        self._log("[守护] 正在手动执行全面自检修复...\n")
        threading.Thread(target=lambda: self._run_guardian_once(force_log=True, force_apply_options=False), daemon=True).start()

    def _toggle_vdisplay(self, action: str = "toggle"):
        def worker():
            ok, msg = RustDeskEngine.toggle_virtual_display(get_app_dir(), action)
            self.after(0, lambda: (
                self._log(f"[虚拟屏] {msg}\n"),
                self.tray.notify("虚拟屏控制", msg[:200]) if self.tray else None,
            ))
        threading.Thread(target=worker, daemon=True).start()

    def _full_exit_and_stop_remote(self):
        self._stop_event.set()
        if self.audio_follow:
            self.audio_follow.stop()
        try:
            self.transport.stop()
        except Exception:
            pass
        try:
            RustDeskEngine.shutdown_only_rustdesk()
        except Exception:
            pass
        if self.api:
            try:
                self.api.stop()
            except Exception:
                pass
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        self.destroy()

    def _get_api_status(self) -> dict:
        _, audio_name = get_default_render_device()
        return {
            "version": APP_VERSION,
            "is_admin": RustDeskEngine.is_admin(),
            "transport_mode": self.transport.name,
            "transport_running": self.transport.is_running() or RustDeskEngine.check_windows_service("Tailscale") == "Running",
            "local_virtual_ip": self.transport.get_local_ip(self.store.data),
            "rustdesk_service": RustDeskEngine.check_windows_service("RustDesk"),
            "port_21118_listening": RustDeskEngine.is_port_listening(21118),
            "audio_follow_enabled": bool(self.store.data.get("audio_follow_enabled", True)),
            "default_audio_output": audio_name,
        }

    def _setup_styles(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TNotebook", background=COLORS["bg"], borderwidth=0)
        style.configure("TNotebook.Tab", background=COLORS["card"], foreground=COLORS["muted"], padding=(12, 9), font=("Microsoft YaHei UI", 9, "bold"), borderwidth=0)
        style.map("TNotebook.Tab", background=[("selected", COLORS["bg"])], foreground=[("selected", COLORS["accent"])])
        style.configure("Dark.Treeview", background=COLORS["card"], foreground=COLORS["text"], fieldbackground=COLORS["card"], rowheight=34, borderwidth=0, font=("Microsoft YaHei UI", 10))
        style.configure("Dark.Treeview.Heading", background="#162032", foreground=COLORS["muted"], relief="flat", font=("Microsoft YaHei UI", 9, "bold"), padding=(8, 8))
        style.map("Dark.Treeview", background=[("selected", "#1E3A5F")], foreground=[("selected", COLORS["text"])])

    def _build_ui(self):
        header = tk.Frame(self, bg=COLORS["card"], padx=18, pady=12)
        header.pack(fill="x", padx=14, pady=(12, 8))

        left = tk.Frame(header, bg=COLORS["card"])
        left.pack(side="left")
        tk.Label(left, text=f"⚡ MyRemoteHub v{APP_VERSION} 专属远控中心", bg=COLORS["card"], fg=COLORS["text"], font=("Microsoft YaHei UI", 14, "bold")).pack(anchor="w")
        tk.Label(left, text="托盘常驻自愈 · 蓝牙音频跟随 · 智能镜像补齐 · 关闭仅停 RustDesk（绝不误伤 ToDesk/向日葵）", bg=COLORS["card"], fg=COLORS["muted"], font=("Microsoft YaHei UI", 9)).pack(anchor="w")

        right = tk.Frame(header, bg=COLORS["card"])
        right.pack(side="right")
        self.rd_status_label = tk.Label(right, text="● 自检中...", bg=COLORS["card"], fg=COLORS["warning"], font=("Microsoft YaHei UI", 9, "bold"))
        self.rd_status_label.pack(side="left", padx=(0, 8))
        self.net_status_label = tk.Label(right, text="● 通道检测中", bg=COLORS["card"], fg=COLORS["warning"], font=("Microsoft YaHei UI", 9, "bold"))
        self.net_status_label.pack(side="left", padx=(0, 8))
        self.local_ip_label = tk.Label(right, text=f"虚拟IP: {self.transport.get_local_ip(self.store.data)}", bg=COLORS["input_bg"], fg=COLORS["accent"], padx=8, pady=4, font=("Consolas", 9))
        self.local_ip_label.pack(side="left", padx=(0, 8))

        tk.Button(right, text="🖥️ 切换虚拟屏", command=lambda: self._toggle_vdisplay("toggle"), bg=COLORS["card_hover"], fg=COLORS["text"], font=("Microsoft YaHei UI", 9), relief="flat", padx=9, pady=5, cursor="hand2").pack(side="left", padx=(0, 6))
        tk.Button(right, text="🔧 自检修复", command=self._manual_heal, bg="#1E3A5F", fg=COLORS["accent"], font=("Microsoft YaHei UI", 9, "bold"), relief="flat", padx=9, pady=5, cursor="hand2").pack(side="left", padx=(0, 6))
        tk.Button(right, text="🛑 退出并关远控", command=self._confirm_full_exit, bg=COLORS["danger"], fg="#FFFFFF", font=("Microsoft YaHei UI", 9, "bold"), relief="flat", padx=9, pady=5, cursor="hand2").pack(side="left")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        self.tab_setup = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.tab_devices = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.tab_network = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.tab_render = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.tab_android = tk.Frame(self.notebook, bg=COLORS["bg"])

        self.notebook.add(self.tab_setup, text="  🚀 启动引导与依赖管理  ")
        self.notebook.add(self.tab_devices, text="  🖥️ 设备与多开远控  ")
        self.notebook.add(self.tab_network, text="  🌐 组网与守护日志  ")
        self.notebook.add(self.tab_render, text="  🎨 渲染与虚拟屏修复  ")
        self.notebook.add(self.tab_android, text="  📱 安卓与二次开发API  ")

        self._build_setup_tab()
        self._build_devices_tab()
        self._build_network_tab()
        self._build_render_tab()
        self._build_android_tab()

    # ---------- Tab 0: 启动引导与依赖管理 ----------
    def _build_setup_tab(self):
        wrap = tk.Frame(self.tab_setup, bg=COLORS["bg"], pady=10)
        wrap.pack(fill="both", expand=True)

        top = tk.Frame(wrap, bg=COLORS["card"], padx=16, pady=12)
        top.pack(fill="x", pady=(0, 10))

        self.mirror_label = tk.Label(
            top,
            text=f"当前版本: v{APP_VERSION}  |  GitHub 最优镜像测速中...",
            bg=COLORS["card"], fg=COLORS["accent"], font=("Microsoft YaHei UI", 10, "bold"),
        )
        self.mirror_label.pack(anchor="w")

        _, cur_audio = get_default_render_device()
        self.audio_follow_var = tk.BooleanVar(value=bool(self.store.data.get("audio_follow_enabled", True)))
        chk_row = tk.Frame(top, bg=COLORS["card"])
        chk_row.pack(fill="x", pady=(8, 8))
        tk.Checkbutton(
            chk_row,
            text=f"🎧 音频跟随守护（连上/断开蓝牙耳机如 M47 稳定 3 秒后自动重连远控）  当前默认输出: {cur_audio or '检测中'}",
            variable=self.audio_follow_var,
            command=self._toggle_audio_follow,
            bg=COLORS["card"], fg=COLORS["text"], selectcolor=COLORS["input_bg"],
            activebackground=COLORS["card"], activeforeground=COLORS["accent"],
            font=("Microsoft YaHei UI", 9),
        ).pack(side="left")

        btns = tk.Frame(top, bg=COLORS["card"])
        btns.pack(fill="x", pady=(4, 0))

        def sbtn(txt, cmd, bg=COLORS["card_hover"], fg=COLORS["text"], bold=False):
            return tk.Button(btns, text=txt, command=cmd, bg=bg, fg=fg, font=("Microsoft YaHei UI", 9, "bold" if bold else "normal"), relief="flat", padx=12, pady=7, cursor="hand2")

        sbtn("📦 自动补齐缺失组件 (智能镜像)", self._download_missing_clicked, COLORS["accent"], "#082F49", True).pack(side="left", padx=(0, 8))
        sbtn("🌐 一键在线升级 (GitHub)", self._run_online_update, COLORS["success"], "#052E16", True).pack(side="left", padx=(0, 8))
        sbtn("🛡️ 管理员一键部署/加固", self._run_admin_setup, "#1E3A5F", COLORS["accent"], True).pack(side="left", padx=(0, 8))
        sbtn("⚡ 重新测速镜像", lambda: threading.Thread(target=self._probe_mirror_async, daemon=True).start()).pack(side="left", padx=(0, 8))
        sbtn("📥 安装 Tailscale", lambda: webbrowser.open(TAILSCALE_INSTALLER_URL)).pack(side="left", padx=(0, 8))
        sbtn("📖 打开图文说明书", self._open_manual).pack(side="left")

        # Dependency table
        tbl_wrap = tk.Frame(wrap, bg=COLORS["card"], padx=2, pady=2)
        tbl_wrap.pack(fill="both", expand=True, pady=(0, 10))
        cols = ("state", "name", "path")
        self.dep_tree = ttk.Treeview(tbl_wrap, columns=cols, show="headings", style="Dark.Treeview", height=6)
        for c, (t, w) in {
            "state": ("状态", 110),
            "name": ("依赖组件 / 软件", 280),
            "path": ("本机路径 / 来源", 620),
        }.items():
            self.dep_tree.heading(c, text=t, anchor="w")
            self.dep_tree.column(c, width=w, anchor="w")
        self.dep_tree.pack(side="left", fill="both", expand=True)

        # Quick status log
        box = tk.Frame(wrap, bg=COLORS["card"], padx=12, pady=8)
        box.pack(fill="both", expand=True)
        tk.Label(box, text="依赖下载与实时运行日志", bg=COLORS["card"], fg=COLORS["muted"], font=("Microsoft YaHei UI", 9, "bold")).pack(anchor="w")
        self.setup_log_text = tk.Text(box, bg=COLORS["input_bg"], fg="#CBD5E1", font=("Consolas", 9), relief="flat", height=7, state="disabled")
        self.setup_log_text.pack(fill="both", expand=True, pady=(4, 0))

    def _toggle_audio_follow(self):
        val = bool(self.audio_follow_var.get())
        self.store.data["audio_follow_enabled"] = val
        self.store.save()
        self._log(f"[AUDIO] 音频跟随守护已{'开启' if val else '关闭'}。\n")

    def _refresh_deps_table(self):
        for i in self.dep_tree.get_children():
            self.dep_tree.delete(i)
        st = get_dependency_status(get_app_dir(), self.store.data.get("tailscale_path", r"C:\Program Files\Tailscale\tailscale.exe"))
        for key, info in st.items():
            badge = "🟢 已就绪" if info["installed"] else "🟠 缺失 (可一键下载)"
            self.dep_tree.insert("", "end", iid=key, values=(badge, info["label"], info["path"]))

    def _probe_mirror_async(self):
        repo = self.store.data.get("github_repo", DEFAULT_GITHUB_REPO)
        name, _, ms, remote_ver = select_best_mirror(repo, force=True)
        if name:
            ver_hint = f"云端最新: v{remote_ver}" + (" (有新版本可升级!)" if remote_ver != APP_VERSION else " (已是最新)")
            txt = f"当前版本: v{APP_VERSION}  |  {ver_hint}  |  最优线路: {name} ({ms} ms)"
            fg = COLORS["warning"] if remote_ver != APP_VERSION else COLORS["success"]
        else:
            txt = f"当前版本: v{APP_VERSION}  |  暂未连上 GitHub / 镜像（仍可离线使用本地补丁）"
            fg = COLORS["warning"]
        self.after(0, lambda: self.mirror_label.config(text=txt, fg=fg))

    def _download_missing_clicked(self):
        def worker():
            self.after(0, lambda: self._log("[依赖] 开始测速最优 GitHub 镜像并补齐缺失组件...\n"))
            ok_c, fail_c = download_missing_dependencies(
                get_app_dir(),
                on_log=lambda m: self.after(0, lambda s=m: self._log(s)),
            )
            self.after(0, self._refresh_deps_table)
            if ok_c > 0 or fail_c > 0:
                self.after(0, lambda: messagebox.showinfo("组件补齐完成", f"成功补齐 {ok_c} 项，失败 {fail_c} 项。\n若首次部署，请再点击「管理员一键部署/加固」。"))
            else:
                self.after(0, lambda: messagebox.showinfo("环境完整", "所有核心本地组件均已就绪，无需下载！"))
        threading.Thread(target=worker, daemon=True).start()

    def _run_online_update(self):
        bat = get_app_dir() / "一键升级本机_Update.bat"
        if bat.exists() and platform.system() == "Windows":
            os.startfile(str(bat))
        else:
            messagebox.showwarning("提示", "未找到 一键升级本机_Update.bat。")

    def _open_manual(self):
        md = get_app_dir() / "使用与故障排查说明书.md"
        if md.exists() and platform.system() == "Windows":
            os.startfile(str(md))
        else:
            messagebox.showinfo("提示", f"说明书路径：{md}")

    def _confirm_full_exit(self):
        if messagebox.askyesno(
            "彻底关闭专属远控中心",
            "确定要彻底退出专属远控中心并关闭个人 RustDesk 远控吗？\n\n"
            "• 将停止 RustDesk 系统服务和后台进程（外部将无法再连入本机）\n"
            "• 绝不影响 ToDesk / 向日葵等其他远控软件\n"
            "• 下次打开「专属远控中心」即可 3 秒自动恢复所有远控",
        ):
            self._full_exit_and_stop_remote()

    # ---------- Tab 1: 设备 ----------
    def _build_devices_tab(self):
        bar = tk.Frame(self.tab_devices, bg=COLORS["bg"], pady=10)
        bar.pack(fill="x")

        def btn(txt, cmd, bg=COLORS["card"], fg=COLORS["text"], bold=False):
            return tk.Button(bar, text=txt, command=cmd, bg=bg, fg=fg, font=("Microsoft YaHei UI", 9, "bold" if bold else "normal"), relief="flat", padx=12, pady=7, cursor="hand2")

        btn("🖥️ 立即远控 (支持多开)", lambda: self._connect_selected("desktop"), COLORS["accent"], "#082F49", True).pack(side="left", padx=(0, 8))
        btn("📁 传文件", lambda: self._connect_selected("file")).pack(side="left", padx=(0, 8))
        btn("🔑 复制密码", self._copy_password).pack(side="left", padx=(0, 8))
        btn("🔄 刷新在线", self._probe_all).pack(side="left", padx=(0, 8))

        btn("🗑️ 删除", self._delete_device, "#3B1D24", "#FCA5A5").pack(side="right")
        btn("✏️ 编辑", self._edit_device).pack(side="right", padx=(0, 8))
        btn("➕ 添加设备", self._add_device, "#1E3A5F", COLORS["accent"], True).pack(side="right", padx=(0, 8))

        wrap = tk.Frame(self.tab_devices, bg=COLORS["card"], padx=2, pady=2)
        wrap.pack(fill="both", expand=True)
        cols = ("status", "type", "name", "ip", "ts_ip", "note")
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", style="Dark.Treeview")
        for c, (t, w) in {
            "status": ("状态", 85), "type": ("类型", 85), "name": ("设备名称", 180),
            "ip": ("EasyTier IP", 140), "ts_ip": ("Tailscale IP", 130), "note": ("备注", 300),
        }.items():
            self.tree.heading(c, text=t, anchor="w")
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _e: self._connect_selected("desktop"))

    def _active_ip(self, dev: dict) -> str:
        if self.store.data.get("transport_mode") == "tailscale" and dev.get("tailscale_ip"):
            return dev["tailscale_ip"]
        return dev.get("ip") or dev.get("tailscale_ip", "")

    def _refresh_device_list(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        for idx, dev in enumerate(self.store.data.get("devices", [])):
            ip = self._active_ip(dev)
            port = int(dev.get("port", 21118))
            key = f"{ip}:{port}"
            st = "🟢 在线" if self.online_status.get(key) is True else ("⚪ 离线" if key in self.online_status else "🔘 未测")
            tp = "📱 安卓" if dev.get("type") == "Android" else "💻 电脑"
            self.tree.insert("", "end", iid=str(idx), values=(st, tp, dev.get("name", ""), dev.get("ip", ""), dev.get("tailscale_ip", ""), dev.get("note", "")))

    def _selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("提示", "请先选中一台设备。")
            return None
        idx = int(sel[0])
        return idx, self.store.data["devices"][idx]

    def _add_device(self):
        dlg = DeviceDialog(self, "添加设备")
        self.wait_window(dlg)
        if dlg.result:
            self.store.data.setdefault("devices", []).append(dlg.result)
            self.store.save()
            self._refresh_device_list()

    def _edit_device(self):
        p = self._selected()
        if not p:
            return
        idx, dev = p
        dlg = DeviceDialog(self, "编辑设备", dev)
        self.wait_window(dlg)
        if dlg.result:
            self.store.data["devices"][idx] = dlg.result
            self.store.save()
            self._refresh_device_list()

    def _delete_device(self):
        p = self._selected()
        if not p:
            return
        idx, dev = p
        if messagebox.askyesno("确认", f"删除设备「{dev['name']}」？"):
            self.store.data["devices"].pop(idx)
            self.store.save()
            self._refresh_device_list()

    def _copy_password(self):
        p = self._selected()
        if not p:
            return
        pwd = p[1].get("password", "") or self.store.data.get("permanent_password", "")
        if not pwd:
            messagebox.showinfo("提示", "该设备未保存固定密码。")
            return
        self.clipboard_clear()
        self.clipboard_append(pwd)
        messagebox.showinfo("已复制", "固定密码已复制到剪贴板。")

    def _connect_selected(self, mode: str):
        p = self._selected()
        if not p:
            return
        _, dev = p
        ip = self._active_ip(dev)
        if not ip:
            messagebox.showwarning("无 IP", "当前通道未配置该设备的虚拟 IP。")
            return
        pwd = dev.get("password") or self.store.data.get("permanent_password", "")
        if pwd:
            self.clipboard_clear()
            self.clipboard_append(pwd)
        self.engine.executable_path = self.store.data.get("rustdesk_path", "")
        try:
            self.engine.connect(ip, int(dev.get("port", 21118)), mode)
        except Exception as e:
            messagebox.showerror("启动失败", str(e))

    def _probe_all(self):
        devs = list(self.store.data.get("devices", []))
        def worker():
            res = {}
            for d in devs:
                ip = self._active_ip(d)
                port = int(d.get("port", 21118))
                res[f"{ip}:{port}"] = self.engine.probe_online(ip, port, 0.8)
            self.after(0, lambda: (self.online_status.update(res), self._refresh_device_list()))
        threading.Thread(target=worker, daemon=True).start()

    # ---------- Tab 2: 组网与守护日志 ----------
    def _build_network_tab(self):
        wrap = tk.Frame(self.tab_network, bg=COLORS["bg"], pady=10)
        wrap.pack(fill="both", expand=True)
        form = tk.Frame(wrap, bg=COLORS["card"], padx=18, pady=12)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)

        self.net_vars = {
            "transport_mode": tk.StringVar(value=self.store.data.get("transport_mode", "tailscale")),
            "permanent_password": tk.StringVar(value=self.store.data.get("permanent_password", "Long.55555")),
            "github_repo": tk.StringVar(value=self.store.data.get("github_repo", DEFAULT_GITHUB_REPO)),
            "network_name": tk.StringVar(value=self.store.data.get("network_name", "")),
            "network_secret": tk.StringVar(value=self.store.data.get("network_secret", "")),
            "local_virtual_ip": tk.StringVar(value=self.store.data.get("local_virtual_ip", "10.144.144.10")),
            "public_peers": tk.StringVar(value=", ".join(self.store.data.get("public_peers", []))),
            "easytier_path": tk.StringVar(value=self.store.data.get("easytier_path", "")),
            "rustdesk_path": tk.StringVar(value=self.store.data.get("rustdesk_path", "")),
            "tailscale_path": tk.StringVar(value=self.store.data.get("tailscale_path", "")),
        }

        tk.Label(form, text="穿透模式", bg=COLORS["card"], fg=COLORS["muted"], width=16, anchor="w").grid(row=0, column=0, sticky="w", pady=4)
        m_row = tk.Frame(form, bg=COLORS["card"])
        m_row.grid(row=0, column=1, columnspan=2, sticky="w")
        for val, lbl in [("tailscale", "Tailscale 安全模式 (推荐：零代理冲突)"), ("easytier", "EasyTier (免登录/去中心化)")]:
            tk.Radiobutton(m_row, text=lbl, variable=self.net_vars["transport_mode"], value=val, bg=COLORS["card"], fg=COLORS["text"], selectcolor=COLORS["input_bg"]).pack(side="left", padx=(0, 14))

        rows = [
            (1, "本机固定密码", "permanent_password", None, None),
            (2, "GitHub 更新仓库", "github_repo", None, None),
            (3, "EasyTier 网络名", "network_name", None, None),
            (4, "EasyTier 密钥", "network_secret", "🎲 随机", lambda: self.net_vars["network_secret"].set(generate_secret(16))),
            (5, "本机虚拟 IP", "local_virtual_ip", None, None),
            (6, "RustDesk 路径", "rustdesk_path", "浏览", lambda: self._browse("rustdesk_path")),
            (7, "Tailscale 路径", "tailscale_path", "浏览", lambda: self._browse("tailscale_path")),
        ]
        for r, lbl, key, btxt, bcmd in rows:
            tk.Label(form, text=lbl, bg=COLORS["card"], fg=COLORS["muted"], width=16, anchor="w").grid(row=r, column=0, sticky="w", pady=3)
            tk.Entry(form, textvariable=self.net_vars[key], bg=COLORS["input_bg"], fg=COLORS["text"], insertbackground=COLORS["text"], relief="flat", highlightthickness=1, highlightbackground=COLORS["border"], font=("Consolas", 9)).grid(row=r, column=1, sticky="ew", ipady=4, padx=(0, 8), pady=3)
            if btxt:
                tk.Button(form, text=btxt, command=bcmd, bg=COLORS["card_hover"], fg=COLORS["text"], relief="flat", padx=10, pady=3).grid(row=r, column=2, pady=3)

        act = tk.Frame(form, bg=COLORS["card"])
        act.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        tk.Button(act, text="💾 保存配置", command=self._save_net, bg=COLORS["accent"], fg="#082F49", font=("Microsoft YaHei UI", 9, "bold"), relief="flat", padx=14, pady=6).pack(side="left", padx=(0, 8))
        self.toggle_net_btn = tk.Button(act, text="启动/重连穿透", command=self._toggle_transport, bg=COLORS["success"], fg="#052E16", font=("Microsoft YaHei UI", 9, "bold"), relief="flat", padx=12, pady=6)
        self.toggle_net_btn.pack(side="left", padx=(0, 8))
        tk.Button(act, text="📋 复制 Clash 零冲突规则", command=self._copy_clash_rules, bg="#1E3A5F", fg=COLORS["accent"], relief="flat", padx=12, pady=6).pack(side="left")

        log_box = tk.Frame(wrap, bg=COLORS["card"], padx=12, pady=8)
        log_box.pack(fill="both", expand=True, pady=(10, 0))
        tk.Label(log_box, text="后台守护与穿透实时日志", bg=COLORS["card"], fg=COLORS["muted"], font=("Microsoft YaHei UI", 9, "bold")).pack(anchor="w")
        self.log_text = tk.Text(log_box, bg=COLORS["input_bg"], fg="#CBD5E1", font=("Consolas", 9), relief="flat", height=8, state="disabled")
        self.log_text.pack(fill="both", expand=True, pady=(4, 0))

    def _browse(self, key: str):
        p = filedialog.askopenfilename()
        if p:
            self.net_vars[key].set(p)

    def _save_net(self):
        peers = [p.strip() for p in self.net_vars["public_peers"].get().split(",") if p.strip()]
        for k in ("transport_mode", "permanent_password", "github_repo", "network_name", "network_secret", "local_virtual_ip", "easytier_path", "rustdesk_path", "tailscale_path"):
            self.store.data[k] = self.net_vars[k].get().strip()
        self.store.data["public_peers"] = peers or ["tcp://public.easytier.cn:11010"]
        self.store.save()
        if not self.transport.is_running():
            mode = self.store.data["transport_mode"]
            self.transport = TRANSPORT_REGISTRY.get(mode, TRANSPORT_REGISTRY["tailscale"])()
        self.local_ip_label.config(text=f"虚拟IP: {self.transport.get_local_ip(self.store.data)}")
        self._refresh_device_list()
        self._refresh_android_card()
        messagebox.showinfo("已保存", "配置已更新，守护线程将自动同步。")

    def _copy_clash_rules(self):
        rule_file = get_app_dir() / "scripts" / "clash_bypass_rules.yaml"
        text = rule_file.read_text(encoding="utf-8") if rule_file.exists() else "未找到规则文件"
        self.clipboard_clear()
        self.clipboard_append(text)
        messagebox.showinfo("已复制", "FlClash / Clash Verge 零冲突直连规则已复制到剪贴板。")

    def _log(self, msg: str):
        for widget in (getattr(self, "log_text", None), getattr(self, "setup_log_text", None)):
            if widget is None:
                continue
            try:
                widget.configure(state="normal")
                widget.insert("end", msg)
                widget.see("end")
                widget.configure(state="disabled")
            except Exception:
                pass

    def _toggle_transport(self):
        if self.transport.is_running() and self.store.data.get("transport_mode") == "easytier":
            self.transport.stop()
            self.net_status_label.config(text="● 穿透已停止", fg=COLORS["warning"])
            self.toggle_net_btn.config(text="启动穿透", bg=COLORS["success"], fg="#052E16")
            return
        mode = self.net_vars["transport_mode"].get()
        self.transport = TRANSPORT_REGISTRY.get(mode, TRANSPORT_REGISTRY["tailscale"])()
        try:
            self.transport.start(
                self.store.data,
                on_log=lambda s: self.after(0, lambda m=s: self._log(m)),
                on_exit=lambda c: self.after(0, lambda: (
                    self.net_status_label.config(text="● 穿透未启动", fg=COLORS["warning"]),
                    self.toggle_net_btn.config(text="启动穿透", bg=COLORS["success"], fg="#052E16"),
                    self._log(f"[退出] code={c}\n"),
                )),
            )
            self.net_status_label.config(text=f"● {mode.upper()} 在线", fg=COLORS["success"])
            if mode == "easytier":
                self.toggle_net_btn.config(text="停止穿透", bg=COLORS["danger"], fg="#FFFFFF")
        except Exception as e:
            messagebox.showerror("启动失败", str(e))

    # ---------- Tab 3: 渲染与虚拟屏修复 ----------
    def _build_render_tab(self):
        wrap = tk.Frame(self.tab_render, bg=COLORS["bg"], pady=10)
        wrap.pack(fill="both", expand=True)
        card = tk.Frame(wrap, bg=COLORS["card"], padx=18, pady=14)
        card.pack(fill="both", expand=True)

        tk.Label(card, text="🎨 SolidWorks (OpenGL) & FlClash (管理员TUN) 防黑屏/不渲染控制中心", bg=COLORS["card"], fg=COLORS["text"], font=("Microsoft YaHei UI", 11, "bold")).pack(anchor="w")
        tk.Label(card, text="根治双显卡跨 GPU 采集黑屏 + Windows UIPI 权限拦截 + 熄屏无头停止渲染三大顽疾", bg=COLORS["card"], fg=COLORS["muted"], font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(2, 10))

        btns = tk.Frame(card, bg=COLORS["card"])
        btns.pack(fill="x", pady=(0, 10))
        tk.Button(btns, text="🔍 1. 运行全面渲染诊断", command=self._run_diag, bg=COLORS["accent"], fg="#082F49", font=("Microsoft YaHei UI", 9, "bold"), relief="flat", padx=12, pady=7).pack(side="left", padx=(0, 8))
        tk.Button(btns, text="⚡ 2. 一键同卡绑定 (RTX 独显)", command=self._fix_gpu, bg=COLORS["success"], fg="#052E16", font=("Microsoft YaHei UI", 9, "bold"), relief="flat", padx=12, pady=7).pack(side="left", padx=(0, 8))
        tk.Button(btns, text="🛡️ 3. 管理员安装全套守护与自启", command=self._run_admin_setup, bg="#1E3A5F", fg=COLORS["accent"], font=("Microsoft YaHei UI", 9, "bold"), relief="flat", padx=12, pady=7).pack(side="left")

        self.diag_text = tk.Text(card, bg=COLORS["input_bg"], fg=COLORS["text"], font=("Consolas", 10), relief="flat", padx=12, pady=10, wrap="word")
        self.diag_text.pack(fill="both", expand=True)
        self._run_diag()

    def _run_diag(self):
        info = run_full_diagnosis(self.store.data.get("rustdesk_path", ""))
        _, audio_name = get_default_render_device()
        lines = [
            "=== 本机图形渲染与远控环境体检报告 ===",
            f"当前权限级别   : {'管理员 (支持全自动自愈与精准启停)' if RustDeskEngine.is_admin() else '普通用户 (建议通过桌面 MyRemoteHub 快捷方式运行)'}",
            f"检测到显卡列表 : {', '.join(info['gpus']) or '未检测到'}",
            f"双显卡环境     : {'是（建议执行“一键同卡绑定”）' if info['dual_gpu_detected'] else '否'}",
            f"虚拟显示器驱动 : {'已安装（可在顶部或托盘一键开关）' if info['virtual_display_detected'] else '未检测到'}",
            f"RustDesk 服务  : {info['rustdesk_service']} | 端口 21118: {'监听中' if RustDeskEngine.is_port_listening(21118) else '未监听'}",
            f"默认音频输出   : {audio_name or '未知'} | 音频跟随守护: {'开启' if self.store.data.get('audio_follow_enabled', True) else '关闭'}",
            f"实时桌面采样   : {info['screen_health'].get('detail')}",
            "",
            "自动定位到的关键软件：",
        ]
        for k, v in info["detected_apps"].items():
            lines.append(f"  • {k:<12}: {v}")
        self.diag_text.configure(state="normal")
        self.diag_text.delete("1.0", "end")
        self.diag_text.insert("1.0", "\n".join(lines))
        self.diag_text.configure(state="disabled")

    def _fix_gpu(self):
        apps = find_target_apps(self.store.data.get("rustdesk_path", ""))
        applied = apply_unified_gpu_binding(apps)
        if applied:
            messagebox.showinfo("绑定成功", "已将以下程序统一绑定至高性能独显：\n\n" + "\n".join(applied))
        else:
            messagebox.showwarning("提示", "未定位到可绑定的目标程序。")

    def _run_admin_setup(self):
        ps1 = get_app_dir() / "scripts" / "setup_admin_all.ps1"
        if not ps1.exists():
            messagebox.showerror("缺失脚本", f"未找到 {ps1}")
            return
        if platform.system() == "Windows":
            params = f'-NoExit -ExecutionPolicy Bypass -File "{ps1}"'
            ctypes.windll.shell32.ShellExecuteW(None, "runas", "powershell.exe", params, str(get_app_dir()), 1)

    # ---------- Tab 4: 安卓与二次开发 API ----------
    def _build_android_tab(self):
        wrap = tk.Frame(self.tab_android, bg=COLORS["bg"], pady=10)
        wrap.pack(fill="both", expand=True)
        card = tk.Frame(wrap, bg=COLORS["card"], padx=18, pady=14)
        card.pack(fill="both", expand=True)

        top = tk.Frame(card, bg=COLORS["card"])
        top.pack(fill="x", pady=(0, 8))
        tk.Label(top, text="📱 安卓端一键配对参数 & 本地二次开发 HTTP API", bg=COLORS["card"], fg=COLORS["text"], font=("Microsoft YaHei UI", 11, "bold")).pack(side="left")
        tk.Button(top, text="📂 打开本地 APK 文件夹", command=self._open_apk_dir, bg=COLORS["card_hover"], fg=COLORS["text"], relief="flat", padx=10, pady=5).pack(side="right", padx=(8, 0))
        tk.Button(top, text="📋 复制安卓配对卡片", command=self._copy_android_card, bg=COLORS["accent"], fg="#082F49", font=("Microsoft YaHei UI", 9, "bold"), relief="flat", padx=12, pady=5).pack(side="right")

        self.android_text = tk.Text(card, bg=COLORS["input_bg"], fg=COLORS["text"], font=("Microsoft YaHei UI", 10), relief="flat", padx=12, pady=10, wrap="word")
        self.android_text.pack(fill="both", expand=True)

    def _open_apk_dir(self):
        apk_dir = get_app_dir() / "android_apks"
        if apk_dir.exists() and platform.system() == "Windows":
            os.startfile(str(apk_dir))

    def _android_text_content(self) -> str:
        c = self.store.data
        peers = ", ".join(c.get("public_peers", []))
        port = c.get("api_port", 17890)
        return (
            "【一、安卓手机 2 个 APK（缺失可在首页一键下载）】\n"
            f"  目录：{get_app_dir() / 'android_apks'}\n"
            "  • EasyTier-v2.7.2-arm64.apk（备用穿透）\n"
            "  • RustDesk-1.5.5-aarch64.apk（手机控电脑 + 免Root被控）\n\n"
            "【二、手机 EasyTier 备用组网参数】\n"
            f"  • 网络名称：{c.get('network_name')}\n"
            f"  • 网络密钥：{c.get('network_secret')}\n"
            f"  • 公共节点：{peers}\n\n"
            "【三、一体化托盘 + 音频跟随守护】\n"
            "  • 右下角托盘挂载期间自动守护 RustDesk 21118 端口，并在切换蓝牙耳机后 3 秒自动重连跟声。\n"
            "  • 右键托盘选择「彻底退出并关闭 RustDesk 远控」可精准关停，不影响 ToDesk / 向日葵。\n\n"
            "【四、预留的本地二次开发 HTTP JSON API】\n"
            f"  • 仅监听本机 127.0.0.1:{port}：\n"
            f"    - GET  http://127.0.0.1:{port}/api/status          (守护/服务/当前默认音频状态)\n"
            f"    - GET  http://127.0.0.1:{port}/api/devices         (设备清单)\n"
            f"    - GET  http://127.0.0.1:{port}/api/render/diagnose (渲染与双显卡体检)\n"
            f"    - POST http://127.0.0.1:{port}/api/connect         (JSON: {{\"ip\":\"100.75.196.12\",\"port\":21118}})\n"
        )

    def _refresh_android_card(self):
        self.android_text.configure(state="normal")
        self.android_text.delete("1.0", "end")
        self.android_text.insert("1.0", self._android_text_content())
        self.android_text.configure(state="disabled")

    def _copy_android_card(self):
        self.clipboard_clear()
        self.clipboard_append(self._android_text_content())
        messagebox.showinfo("已复制", "安卓配对信息已复制到剪贴板。")


def main():
    args = set(sys.argv[1:])
    mutex = acquire_single_instance_mutex()
    if mutex is None:
        SHOW_FLAG_PATH.write_text("show", encoding="utf-8")
        return

    if "--wake-or-task" in args and platform.system() == "Windows":
        try:
            ctypes.windll.kernel32.CloseHandle(mutex)
        except Exception:
            pass
        SHOW_FLAG_PATH.write_text("show", encoding="utf-8")
        subprocess.run(
            ["schtasks", "/run", "/tn", "MyRemoteHub_AutoStart"],
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return

    app = MyRemoteHubApp(start_in_tray=("--tray" in args))
    app.mainloop()


if __name__ == "__main__":
    main()
