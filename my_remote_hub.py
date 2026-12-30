#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MyRemoteHub v3.0 - 0服务器版专属远程控制中心 (一体化托盘守护版)
特性:
  1. 开机免弹窗静默自启到系统托盘，单入口接管全部个人远控组件
  2. 后台 15 秒自愈守护 (Watchdog)：自动看护 0字节联接 / RustDesk 服务 / 21118 端口 / Tailscale 安全模式
  3. 精准生命周期隔离：关闭本中心及后台时，仅彻底关闭本套件 RustDesk 远控，绝不影响 ToDesk / 向日葵等其他软件
  4. 内置虚拟屏一键开关、SolidWorks/FlClash 同卡渲染修复、本地 HTTP JSON API
"""

import ctypes
import os
import platform
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from core.config import ConfigStore, generate_secret, get_app_dir
from core.plugin_api import LocalControlAPI
from core.remote_engine import RustDeskEngine
from core.render_guard import apply_unified_gpu_binding, find_target_apps, run_full_diagnosis
from core.transport import TRANSPORT_REGISTRY
from core.tray_icon import WinTrayIcon

APP_TITLE = "MyRemoteHub v3.0 · 专属远程控制中心 (一体化托盘守护版)"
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
    """Return mutex handle if we are the first instance, else None."""
    if platform.system() != "Windows":
        return True
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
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
        self.geometry("1080x740")
        self.minsize(960, 640)
        self.configure(bg=COLORS["bg"])

        self.store = ConfigStore()
        self.store.data.setdefault("permanent_password", "Long.55555")
        self.engine = RustDeskEngine(self.store.data.get("rustdesk_path", ""))
        mode = self.store.data.get("transport_mode", "tailscale")
        self.transport = TRANSPORT_REGISTRY.get(mode, TRANSPORT_REGISTRY["tailscale"])()
        self.online_status: dict[str, bool] = {}

        self._stop_event = threading.Event()
        self._tray_hint_shown = False
        self._guardian_lock = threading.Lock()
        self.tray: WinTrayIcon | None = None

        self._setup_styles()
        self._build_ui()
        self._refresh_device_list()
        self._refresh_android_card()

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

        # 启动系统托盘图标
        if platform.system() == "Windows":
            self._init_tray()

        # 窗口右上角关闭按钮 -> 隐藏到托盘持续守护，不中断远控
        self.protocol("WM_DELETE_WINDOW", self._hide_to_tray)

        if start_in_tray:
            self.withdraw()

        # 启动时自动加载所有本套件组件 + 开启 15 秒后台自愈守护
        threading.Thread(target=self._startup_and_watchdog_loop, daemon=True).start()
        self.after(500, self._poll_show_flag)

    def _init_tray(self):
        menu = [
            ("打开专属远控中心", lambda: self.after(0, self._show_window)),
            ("立即自检修复 RustDesk", lambda: self.after(0, self._manual_heal)),
            (None, None),
            ("开启虚拟屏 (防熄屏白屏)", lambda: self.after(0, lambda: self._toggle_vdisplay("on"))),
            ("关闭虚拟屏 (恢复物理屏)", lambda: self.after(0, lambda: self._toggle_vdisplay("off"))),
            (None, None),
            ("彻底退出并关闭 RustDesk 远控", lambda: self.after(0, self._full_exit_and_stop_remote)),
        ]
        self.tray = WinTrayIcon(
            tooltip="MyRemoteHub 专属远控中心 · 守护启动中...",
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
                    "RustDesk 远控持续守护中。如需关闭远控，请右键托盘图标选择「彻底退出并关闭 RustDesk 远控」。",
                )
        else:
            self._full_exit_and_stop_remote()

    def _startup_and_watchdog_loop(self):
        # 首次启动立即自检并加载全部必要组件
        self._run_guardian_once(force_log=True)
        # 如果是 EasyTier 模式，启动时自动拉起 EasyTier
        if self.store.data.get("transport_mode") == "easytier" and not self.transport.is_running():
            self.after(0, self._ensure_easytier_started)

        # 后台 15 秒周期自愈巡检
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
                self.tray.update_tooltip(f"MyRemoteHub 专属远控中心 · 守护正常 ({ip}:21118)")
        else:
            admin_hint = "" if RustDeskEngine.is_admin() else " (需管理员)"
            self.rd_status_label.config(text=f"● RustDesk 异常{admin_hint}", fg=COLORS["danger"])
            if self.tray:
                self.tray.update_tooltip(f"MyRemoteHub 专属远控中心 · 正在尝试自愈{admin_hint}")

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
        """彻底退出专属远控中心：仅停止本套件 RustDesk 远控，绝不影响 ToDesk / 向日葵"""
        self._stop_event.set()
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
        return {
            "version": "3.0.0",
            "is_admin": RustDeskEngine.is_admin(),
            "transport_mode": self.transport.name,
            "transport_running": self.transport.is_running() or RustDeskEngine.check_windows_service("Tailscale") == "Running",
            "local_virtual_ip": self.transport.get_local_ip(self.store.data),
            "rustdesk_service": RustDeskEngine.check_windows_service("RustDesk"),
            "port_21118_listening": RustDeskEngine.is_port_listening(21118),
        }

    def _setup_styles(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TNotebook", background=COLORS["bg"], borderwidth=0)
        style.configure("TNotebook.Tab", background=COLORS["card"], foreground=COLORS["muted"], padding=(14, 10), font=("Microsoft YaHei UI", 9, "bold"), borderwidth=0)
        style.map("TNotebook.Tab", background=[("selected", COLORS["bg"])], foreground=[("selected", COLORS["accent"])])
        style.configure("Dark.Treeview", background=COLORS["card"], foreground=COLORS["text"], fieldbackground=COLORS["card"], rowheight=36, borderwidth=0, font=("Microsoft YaHei UI", 10))
        style.configure("Dark.Treeview.Heading", background="#162032", foreground=COLORS["muted"], relief="flat", font=("Microsoft YaHei UI", 9, "bold"), padding=(8, 8))
        style.map("Dark.Treeview", background=[("selected", "#1E3A5F")], foreground=[("selected", COLORS["text"])])

    def _build_ui(self):
        header = tk.Frame(self, bg=COLORS["card"], padx=18, pady=12)
        header.pack(fill="x", padx=14, pady=(12, 8))

        left = tk.Frame(header, bg=COLORS["card"])
        left.pack(side="left")
        tk.Label(left, text="⚡ MyRemoteHub v3.0 专属远控中心", bg=COLORS["card"], fg=COLORS["text"], font=("Microsoft YaHei UI", 14, "bold")).pack(anchor="w")
        tk.Label(left, text="托盘常驻自愈守护 · 仅接管个人 RustDesk（关闭即全停，绝不误伤 ToDesk/向日葵）", bg=COLORS["card"], fg=COLORS["muted"], font=("Microsoft YaHei UI", 9)).pack(anchor="w")

        right = tk.Frame(header, bg=COLORS["card"])
        right.pack(side="right")
        self.rd_status_label = tk.Label(right, text="● 自检中...", bg=COLORS["card"], fg=COLORS["warning"], font=("Microsoft YaHei UI", 9, "bold"))
        self.rd_status_label.pack(side="left", padx=(0, 10))
        self.net_status_label = tk.Label(right, text="● 通道检测中", bg=COLORS["card"], fg=COLORS["warning"], font=("Microsoft YaHei UI", 9, "bold"))
        self.net_status_label.pack(side="left", padx=(0, 10))
        self.local_ip_label = tk.Label(right, text=f"虚拟IP: {self.transport.get_local_ip(self.store.data)}", bg=COLORS["input_bg"], fg=COLORS["accent"], padx=8, pady=4, font=("Consolas", 9))
        self.local_ip_label.pack(side="left", padx=(0, 8))

        tk.Button(right, text="🖥️ 切换虚拟屏", command=lambda: self._toggle_vdisplay("toggle"), bg=COLORS["card_hover"], fg=COLORS["text"], font=("Microsoft YaHei UI", 9), relief="flat", padx=10, pady=5, cursor="hand2").pack(side="left", padx=(0, 6))
        tk.Button(right, text="🔧 自检修复", command=self._manual_heal, bg="#1E3A5F", fg=COLORS["accent"], font=("Microsoft YaHei UI", 9, "bold"), relief="flat", padx=10, pady=5, cursor="hand2").pack(side="left", padx=(0, 6))
        tk.Button(right, text="🛑 退出并关远控", command=self._confirm_full_exit, bg=COLORS["danger"], fg="#FFFFFF", font=("Microsoft YaHei UI", 9, "bold"), relief="flat", padx=10, pady=5, cursor="hand2").pack(side="left")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        self.tab_devices = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.tab_network = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.tab_render = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.tab_android = tk.Frame(self.notebook, bg=COLORS["bg"])

        self.notebook.add(self.tab_devices, text="  🖥️ 设备与多开远控  ")
        self.notebook.add(self.tab_network, text="  🌐 0服务器组网与守护日志  ")
        self.notebook.add(self.tab_render, text="  🎨 SolidWorks/FlClash 渲染修复  ")
        self.notebook.add(self.tab_android, text="  📱 安卓配对与二次开发API  ")

        self._build_devices_tab()
        self._build_network_tab()
        self._build_render_tab()
        self._build_android_tab()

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
            "ip": ("EasyTier IP", 140), "ts_ip": ("Tailscale IP", 130), "note": ("备注", 280),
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

    # ---------- Tab 2: 0服务器组网与守护日志 ----------
    def _build_network_tab(self):
        wrap = tk.Frame(self.tab_network, bg=COLORS["bg"], pady=10)
        wrap.pack(fill="both", expand=True)
        form = tk.Frame(wrap, bg=COLORS["card"], padx=18, pady=14)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)

        self.net_vars = {
            "transport_mode": tk.StringVar(value=self.store.data.get("transport_mode", "tailscale")),
            "permanent_password": tk.StringVar(value=self.store.data.get("permanent_password", "Long.55555")),
            "network_name": tk.StringVar(value=self.store.data.get("network_name", "")),
            "network_secret": tk.StringVar(value=self.store.data.get("network_secret", "")),
            "local_virtual_ip": tk.StringVar(value=self.store.data.get("local_virtual_ip", "10.144.144.10")),
            "public_peers": tk.StringVar(value=", ".join(self.store.data.get("public_peers", []))),
            "easytier_path": tk.StringVar(value=self.store.data.get("easytier_path", "")),
            "rustdesk_path": tk.StringVar(value=self.store.data.get("rustdesk_path", "")),
            "tailscale_path": tk.StringVar(value=self.store.data.get("tailscale_path", "")),
        }

        tk.Label(form, text="穿透模式", bg=COLORS["card"], fg=COLORS["muted"], width=16, anchor="w").grid(row=0, column=0, sticky="w", pady=5)
        m_row = tk.Frame(form, bg=COLORS["card"])
        m_row.grid(row=0, column=1, columnspan=2, sticky="w")
        for val, lbl in [("tailscale", "Tailscale 安全模式 (推荐：零代理冲突)"), ("easytier", "EasyTier (免登录/去中心化)")]:
            tk.Radiobutton(m_row, text=lbl, variable=self.net_vars["transport_mode"], value=val, bg=COLORS["card"], fg=COLORS["text"], selectcolor=COLORS["input_bg"]).pack(side="left", padx=(0, 14))

        rows = [
            (1, "本机固定密码", "permanent_password", None, None),
            (2, "EasyTier 网络名", "network_name", None, None),
            (3, "EasyTier 密钥", "network_secret", "🎲 随机", lambda: self.net_vars["network_secret"].set(generate_secret(16))),
            (4, "本机虚拟 IP", "local_virtual_ip", None, None),
            (5, "公共打洞节点", "public_peers", None, None),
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
        for k in ("transport_mode", "permanent_password", "network_name", "network_secret", "local_virtual_ip", "easytier_path", "rustdesk_path", "tailscale_path"):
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
        try:
            self.log_text.configure(state="normal")
            self.log_text.insert("end", msg)
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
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

    # ---------- Tab 3: SolidWorks / FlClash 渲染修复 ----------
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
        lines = [
            "=== 本机图形渲染与远控环境体检报告 ===",
            f"当前权限级别   : {'管理员 (支持全自动自愈与精准启停)' if RustDeskEngine.is_admin() else '普通用户 (建议通过「启动专属远控中心.bat」高权限运行)'}",
            f"检测到显卡列表 : {', '.join(info['gpus']) or '未检测到'}",
            f"双显卡环境     : {'是（建议执行“一键同卡绑定”）' if info['dual_gpu_detected'] else '否'}",
            f"虚拟显示器驱动 : {'已安装（可在顶部或托盘一键开关）' if info['virtual_display_detected'] else '未检测到'}",
            f"RustDesk 服务  : {info['rustdesk_service']} | 端口 21118: {'监听中' if RustDeskEngine.is_port_listening(21118) else '未监听'}",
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

    # ---------- Tab 4: 安卓配对与二次开发 API ----------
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
            "【一、安卓手机 2 个 APK 已为你提前下载到本地】\n"
            f"  目录：{get_app_dir() / 'android_apks'}\n"
            "  • EasyTier-v2.7.2-arm64.apk（外网穿透）\n"
            "  • RustDesk-1.5.5-aarch64.apk（手机控电脑 + 免Root被控）\n\n"
            "【二、手机 EasyTier 组网参数（照填即可）】\n"
            f"  • 网络名称：{c.get('network_name')}\n"
            f"  • 网络密钥：{c.get('network_secret')}\n"
            f"  • 公共节点：{peers}\n"
            "  • 手机虚拟 IP：10.144.144.20（电脑主机 IP：10.144.144.10）\n\n"
            "【三、一体化托盘守护说明】\n"
            "  • 只要右下角托盘挂着「专属远控中心」，RustDesk 21118 端口与服务会自动保持在线。\n"
            "  • 右键托盘选择「彻底退出并关闭 RustDesk 远控」可一键关停本机个人远控，不影响 ToDesk / 向日葵。\n\n"
            "【四、预留的二次开发与 WorkBuddy 扩展接口】\n"
            f"  • 本地 HTTP JSON API（仅监听本机 127.0.0.1:{port}）：\n"
            f"    - GET  http://127.0.0.1:{port}/api/status          (守护与服务状态)\n"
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
        # 已有实例在后台托盘运行 -> 通知它弹出主界面后直接退出
        SHOW_FLAG_PATH.write_text("show", encoding="utf-8")
        return

    if "--wake-or-task" in args and platform.system() == "Windows":
        # 未运行实例时，通过已注册的最高权限计划任务静默拉起（免 UAC 弹窗），并弹出界面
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
