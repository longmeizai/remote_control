#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MyRemoteHub v2.0 图形化安装向导 (支持任意新电脑自定义安装目录 + 自动配置防白屏与直连 + 附带安卓APK)
"""

import json
import os
import platform
import shutil
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

COLORS = {
    "bg": "#0F172A",
    "card": "#1E293B",
    "border": "#334155",
    "text": "#F8FAFC",
    "muted": "#94A3B8",
    "accent": "#38BDF8",
    "success": "#22C55E",
    "input_bg": "#0B1220",
}


def get_source_dir() -> Path:
    return Path(__file__).resolve().parent


def ensure_rustdesk_direct_ip():
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return
    cfg_dir = Path(appdata) / "RustDesk" / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    toml_path = cfg_dir / "RustDesk2.toml"
    txt = toml_path.read_text(encoding="utf-8") if toml_path.exists() else "[options]\n"
    if "[options]" not in txt:
        txt = txt.rstrip() + "\n\n[options]\n"
    if "direct-server" not in txt:
        txt = txt.rstrip() + "\ndirect-server = 'Y'\n"
    if "verification-method" not in txt:
        txt = txt.rstrip() + "\nverification-method = 'use-both-passwords'\n"
    toml_path.write_text(txt, encoding="utf-8")


def set_flutter_warp_env():
    if platform.system() == "Windows":
        subprocess.run(["setx", "ANGLE_DEFAULT_PLATFORM", "warp"], capture_output=True)


def create_desktop_shortcut(install_dir: Path):
    if platform.system() != "Windows":
        return
    pyw = shutil.which("pythonw.exe") or shutil.which("python.exe") or sys.executable
    if pyw.lower().endswith("python.exe"):
        candidate = pyw[:-10] + "pythonw.exe"
        if os.path.isfile(candidate):
            pyw = candidate
    desktop = Path(os.environ.get("USERPROFILE", "")) / "Desktop"
    lnk = desktop / "专属远控中心.lnk"
    ps = (
        f'$ws = New-Object -ComObject WScript.Shell; '
        f'$sc = $ws.CreateShortcut("{lnk}"); '
        f'$sc.TargetPath = "{pyw}"; '
        f'$sc.Arguments = "`"{install_dir / "my_remote_hub.py"}`""; '
        f'$sc.WorkingDirectory = "{install_dir}"; '
        f'$sc.Description = "MyRemoteHub v2.0 专属远程控制中心"; '
        f'$sc.Save()'
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True)


class InstallerWizard(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("MyRemoteHub v2.0 · 专属远程控制中心 安装向导")
        self.geometry("680x560")
        self.resizable(False, False)
        self.configure(bg=COLORS["bg"])

        self.src_dir = get_source_dir()
        preset = {}
        preset_cfg = self.src_dir / "config.json"
        if preset_cfg.exists():
            try:
                preset = json.loads(preset_cfg.read_text(encoding="utf-8"))
            except Exception:
                pass

        self.vars = {
            "install_dir": tk.StringVar(value=r"D:\MyRemoteHub"),
            "network_name": tk.StringVar(value=preset.get("network_name", "my-remote-lan")),
            "network_secret": tk.StringVar(value=preset.get("network_secret", "")),
            "virtual_ip": tk.StringVar(value="10.144.144.11"),
            "enable_direct_ip": tk.BooleanVar(value=True),
            "fix_white_screen": tk.BooleanVar(value=True),
            "create_shortcut": tk.BooleanVar(value=True),
            "run_admin_setup": tk.BooleanVar(value=True),
        }

        self._build_ui()

    def _build_ui(self):
        hdr = tk.Frame(self, bg=COLORS["card"], padx=22, pady=16)
        hdr.pack(fill="x")
        tk.Label(hdr, text="⚡ MyRemoteHub v2.0 安装向导", bg=COLORS["card"], fg=COLORS["text"], font=("Microsoft YaHei UI", 15, "bold")).pack(anchor="w")
        tk.Label(hdr, text="可自由选择安装位置（不占 C 盘）· 自动配置 0 服务器穿透、直连与防白屏 · 内附安卓 APK", bg=COLORS["card"], fg=COLORS["muted"], font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(3, 0))

        body = tk.Frame(self, bg=COLORS["bg"], padx=24, pady=16)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)

        def row_entry(r, label, key, browse=False):
            tk.Label(body, text=label, bg=COLORS["bg"], fg=COLORS["muted"], font=("Microsoft YaHei UI", 9)).grid(row=r, column=0, sticky="w", pady=6)
            tk.Entry(
                body, textvariable=self.vars[key], bg=COLORS["input_bg"], fg=COLORS["text"],
                insertbackground=COLORS["text"], relief="flat", highlightthickness=1,
                highlightbackground=COLORS["border"], highlightcolor=COLORS["accent"], font=("Consolas", 10),
            ).grid(row=r, column=1, sticky="ew", ipady=5, padx=(10, 8), pady=6)
            if browse:
                tk.Button(body, text="选择路径...", command=self._choose_dir, bg=COLORS["card"], fg=COLORS["text"], relief="flat", padx=10, pady=4, cursor="hand2").grid(row=r, column=2, pady=6)

        row_entry(0, "安装目录", "install_dir", browse=True)
        row_entry(1, "私有网络名", "network_name")
        row_entry(2, "私有网络密钥", "network_secret")
        row_entry(3, "本机虚拟 IP", "virtual_ip")

        tk.Label(body, text="（每台电脑/手机的虚拟 IP 最后一位不能重复，如主力机 .10、新电脑 .11、手机 .20）", bg=COLORS["bg"], fg=COLORS["muted"], font=("Microsoft YaHei UI", 8)).grid(row=4, column=1, columnspan=2, sticky="w", padx=(10, 0), pady=(0, 10))

        checks = [
            ("enable_direct_ip", "自动开启 RustDesk「直接 IP 访问」配置（无需手动进白屏设置页）"),
            ("fix_white_screen", "自动修复 Flutter/ANGLE 远程白屏（同时解决 RustDesk 与 FlClash 白屏）"),
            ("create_shortcut", "在桌面创建「专属远控中心」快捷方式"),
            ("run_admin_setup", "安装完成后调用管理员脚本注册 RustDesk 服务与私有网段防火墙"),
        ]
        for idx, (k, txt) in enumerate(checks, start=5):
            tk.Checkbutton(
                body, text=txt, variable=self.vars[k], bg=COLORS["bg"], fg=COLORS["text"],
                selectcolor=COLORS["card"], activebackground=COLORS["bg"], activeforeground=COLORS["accent"],
                font=("Microsoft YaHei UI", 9),
            ).grid(row=idx, column=0, columnspan=3, sticky="w", pady=3)

        self.status_lbl = tk.Label(body, text="准备就绪，点击下方按钮开始安装。", bg=COLORS["bg"], fg=COLORS["accent"], font=("Microsoft YaHei UI", 9))
        self.status_lbl.grid(row=10, column=0, columnspan=3, sticky="w", pady=(14, 8))

        btns = tk.Frame(body, bg=COLORS["bg"])
        btns.grid(row=11, column=0, columnspan=3, sticky="e", pady=(6, 0))
        tk.Button(btns, text="取消", command=self.destroy, bg=COLORS["card"], fg=COLORS["text"], relief="flat", padx=16, pady=8).pack(side="left", padx=(0, 10))
        tk.Button(btns, text="🚀 开始安装到所选目录", command=self._install, bg=COLORS["success"], fg="#052E16", font=("Microsoft YaHei UI", 10, "bold"), relief="flat", padx=20, pady=8, cursor="hand2").pack(side="left")

    def _choose_dir(self):
        d = filedialog.askdirectory(title="选择安装目录（推荐 D 盘或 E 盘）")
        if d:
            self.vars["install_dir"].set(os.path.join(d, "MyRemoteHub"))

    def _install(self):
        dst = Path(self.vars["install_dir"].get().strip())
        if not str(dst):
            messagebox.showwarning("路径为空", "请选择有效的安装目录。")
            return
        self.status_lbl.config(text="正在复制程序、穿透引擎与安卓 APK 到目标目录...")
        self.update()

        try:
            dst.mkdir(parents=True, exist_ok=True)
            for item in ("my_remote_hub.py", "README_验收与二次开发手册.md", "core", "bin", "android_apks", "scripts"):
                s = self.src_dir / item
                t = dst / item
                if not s.exists():
                    continue
                if s.is_dir():
                    if t.exists():
                        shutil.rmtree(t, ignore_errors=True)
                    shutil.copytree(s, t)
                else:
                    shutil.copy2(s, t)

            # 生成适配新安装目录的 config.json
            cfg_path = dst / "config.json"
            base_cfg = {}
            if (self.src_dir / "config.json").exists():
                base_cfg = json.loads((self.src_dir / "config.json").read_text(encoding="utf-8"))
            base_cfg["network_name"] = self.vars["network_name"].get().strip()
            base_cfg["network_secret"] = self.vars["network_secret"].get().strip()
            base_cfg["local_virtual_ip"] = self.vars["virtual_ip"].get().strip()
            base_cfg["easytier_path"] = str(dst / "bin" / "easytier-core.exe")
            base_cfg["rustdesk_path"] = str(dst / "bin" / "rustdesk" / "rustdesk.exe")
            cfg_path.write_text(json.dumps(base_cfg, ensure_ascii=False, indent=2), encoding="utf-8")

            if self.vars["enable_direct_ip"].get():
                ensure_rustdesk_direct_ip()
            if self.vars["fix_white_screen"].get():
                set_flutter_warp_env()
            if self.vars["create_shortcut"].get():
                create_desktop_shortcut(dst)

            self.status_lbl.config(text=f"✅ 安装成功！已部署至 {dst}")
            self.update()

            if self.vars["run_admin_setup"].get() and platform.system() == "Windows":
                ps1 = dst / "scripts" / "setup_admin_all.ps1"
                if ps1.exists():
                    subprocess.Popen(["powershell", "-Command", f'Start-Process powershell -Verb RunAs -ArgumentList "-ExecutionPolicy Bypass -File `"{ps1}`""'])

            if messagebox.askyesno(
                "安装完成",
                f"已成功安装到：\n{dst}\n\n• 桌面快捷方式「专属远控中心」已创建\n• 安卓手机 APK 位于：{dst / 'android_apks'}\n\n是否立即打开「专属远控中心」？",
            ):
                subprocess.Popen([sys.executable, str(dst / "my_remote_hub.py")], cwd=str(dst))
            self.destroy()
        except Exception as e:
            messagebox.showerror("安装失败", str(e))


if __name__ == "__main__":
    InstallerWizard().mainloop()
