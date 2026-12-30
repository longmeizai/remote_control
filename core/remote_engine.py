# -*- coding: utf-8 -*-
"""
抽象远控引擎接口 (RemoteEngine) & 个人 RustDesk 守护控制器
内置实现:
  - RustDeskEngine: 支持 Direct IP 多开控制、文件传输、服务自愈守护、精准退出关闭
  - 严格隔离: 关闭远控时仅停止本套件 RustDesk 服务与进程，绝不影响 ToDesk / 向日葵等其他软件。
"""

from abc import ABC, abstractmethod
import ctypes
import os
from pathlib import Path
import platform
import socket
import subprocess
import time


NO_WIN = subprocess.CREATE_NO_WINDOW if platform.system() == "Windows" else 0


class RemoteEngine(ABC):
    name: str = "base"

    @abstractmethod
    def connect(self, target_ip: str, port: int = 21118, mode: str = "desktop") -> None:
        pass

    @abstractmethod
    def probe_online(self, target_ip: str, port: int = 21118, timeout: float = 0.8) -> bool:
        pass


class RustDeskEngine(RemoteEngine):
    name = "rustdesk"
    JUNCTION_DIR = r"C:\Program Files\RustDesk"

    def __init__(self, executable_path: str = ""):
        self.executable_path = executable_path

    def connect(self, target_ip: str, port: int = 21118, mode: str = "desktop") -> None:
        if not self.executable_path or not os.path.isfile(self.executable_path):
            raise FileNotFoundError("未检测到 RustDesk 可执行文件，请先安装或在配置页指定路径。")
        target = target_ip.strip()
        if int(port) != 21118:
            target = f"{target}:{int(port)}"
        flag = "--file-transfer" if mode == "file" else "--connect"
        env = dict(os.environ)
        env["ANGLE_DEFAULT_PLATFORM"] = "warp"
        subprocess.Popen([self.executable_path, flag, target], env=env)

    def probe_online(self, target_ip: str, port: int = 21118, timeout: float = 0.8) -> bool:
        if not target_ip:
            return False
        try:
            with socket.create_connection((target_ip.strip(), int(port)), timeout=timeout):
                return True
        except OSError:
            return False

    @staticmethod
    def is_admin() -> bool:
        if platform.system() != "Windows":
            return False
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False

    @staticmethod
    def check_windows_service(service_name: str = "RustDesk") -> str:
        if platform.system() != "Windows":
            return "N/A"
        try:
            res = subprocess.run(
                ["sc", "query", service_name],
                capture_output=True,
                text=True,
                encoding="gbk",
                errors="replace",
                timeout=3,
                creationflags=NO_WIN,
            )
            out = res.stdout
            if "RUNNING" in out:
                return "Running"
            if "STOPPED" in out:
                return "Stopped"
            if "START_PENDING" in out:
                return "StartPending"
            return "NotInstalled"
        except Exception:
            return "Unknown"

    @staticmethod
    def is_port_listening(port: int = 21118) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", int(port)), timeout=0.4):
                return True
        except OSError:
            return False

    @classmethod
    def ensure_ready(
        cls,
        project_dir: Path,
        permanent_password: str = "Long.55555",
        transport_mode: str = "tailscale",
        tailscale_exe: str = r"C:\Program Files\Tailscale\tailscale.exe",
        force_apply_options: bool = False,
    ) -> tuple[bool, list[str]]:
        """
        自愈守护：保证 0字节联接 + RustDesk 系统服务 + 21118 端口 + Tailscale(安全模式) 就绪。
        仅在缺失或异常时才执行修复动作，平时零开销。
        """
        logs: list[str] = []
        if platform.system() != "Windows":
            return False, ["非 Windows 环境"]

        target_dir = project_dir / "bin" / "rustdesk"
        junction_exe = Path(cls.JUNCTION_DIR) / "rustdesk.exe"

        # 1. 检测 0 字节目录联接 C:\Program Files\RustDesk
        junction_ok = junction_exe.is_file()
        svc_status = cls.check_windows_service("RustDesk")
        port_ok = cls.is_port_listening(21118)
        ts_ok = True
        if transport_mode == "tailscale" and os.path.isfile(tailscale_exe):
            ts_ok = cls.check_windows_service("Tailscale") == "Running"

        if junction_ok and svc_status == "Running" and port_ok and ts_ok and not force_apply_options:
            return True, ["[OK] RustDesk 服务与 21118 端口、网络通道均正常"]

        if not cls.is_admin():
            return False, ["[WARN] 当前非管理员权限，无法自动修复系统服务或联接（请通过“专属远控中心”高权限入口启动）"]

        # 修复 1: 联接
        if not junction_ok:
            if not (target_dir / "rustdesk.exe").is_file():
                return False, [f"[ERR] 未找到本体程序: {target_dir / 'rustdesk.exe'}"]
            if os.path.exists(cls.JUNCTION_DIR):
                subprocess.run(["cmd", "/c", "rmdir", "/s", "/q", cls.JUNCTION_DIR], creationflags=NO_WIN, timeout=10)
            res = subprocess.run(
                ["cmd", "/c", "mklink", "/J", cls.JUNCTION_DIR, str(target_dir)],
                capture_output=True, text=True, encoding="gbk", errors="replace", creationflags=NO_WIN, timeout=10,
            )
            logs.append(f"[FIX] 已重建 0 字节联接 -> {target_dir} (rc={res.returncode})")

        # 修复 2: RustDesk 系统服务
        need_options = force_apply_options
        svc_status = cls.check_windows_service("RustDesk")
        if svc_status == "NotInstalled":
            bin_path = f'"{junction_exe}" --service'
            subprocess.run(
                ["sc", "create", "RustDesk", f"binPath= {bin_path}", "start=", "auto", "DisplayName=", "RustDesk Service (MyRemoteHub)"],
                capture_output=True, creationflags=NO_WIN, timeout=10,
            )
            subprocess.run(
                ["sc", "failure", "RustDesk", "reset=", "86400", "actions=", "restart/5000/restart/5000/restart/5000"],
                capture_output=True, creationflags=NO_WIN, timeout=10,
            )
            logs.append("[FIX] 已重新注册 RustDesk 系统服务")
            need_options = True
        else:
            subprocess.run(["sc", "config", "RustDesk", "start=", "auto"], capture_output=True, creationflags=NO_WIN, timeout=10)

        if cls.check_windows_service("RustDesk") != "Running":
            subprocess.run(["sc", "start", "RustDesk"], capture_output=True, creationflags=NO_WIN, timeout=10)
            time.sleep(2.0)
            logs.append("[FIX] 已启动 RustDesk 系统服务")

        # 补齐关键选项与固定密码（首次修复或端口仍未监听时执行）
        if need_options or not cls.is_port_listening(21118):
            pwd = (permanent_password or "Long.55555").strip()
            for args in [
                ["--password", pwd],
                ["--option", "verification-method", "use-both-passwords"],
                ["--option", "approve-mode", "both"],
                ["--option", "direct-server", "Y"],
                ["--option", "allow-logon-screen-password", "Y"],
            ]:
                subprocess.run([str(junction_exe), *args], capture_output=True, creationflags=NO_WIN, timeout=10)
            subprocess.run(["sc", "stop", "RustDesk"], capture_output=True, creationflags=NO_WIN, timeout=10)
            time.sleep(1.2)
            subprocess.run(["sc", "start", "RustDesk"], capture_output=True, creationflags=NO_WIN, timeout=10)
            time.sleep(2.0)
            logs.append("[FIX] 已同步 RustDesk 直连(21118)/锁屏访问/固定密码配置并重启服务")

        # 修复 3: Tailscale 安全模式（绝不接管 DNS/路由，与 FlClash/ClashVerge 零冲突）
        if transport_mode == "tailscale" and os.path.isfile(tailscale_exe):
            if cls.check_windows_service("Tailscale") != "Running":
                subprocess.run(["sc", "start", "Tailscale"], capture_output=True, creationflags=NO_WIN, timeout=10)
                time.sleep(1.5)
                subprocess.run(
                    [tailscale_exe, "up", "--accept-dns=false", "--accept-routes=false", "--unattended"],
                    capture_output=True, creationflags=NO_WIN, timeout=15,
                )
                logs.append("[FIX] 已安全模式拉起 Tailscale")

        final_ok = cls.check_windows_service("RustDesk") == "Running" and cls.is_port_listening(21118)
        if final_ok:
            logs.append("[OK] 自检修复完成，RustDesk 21118 已恢复就绪")
        else:
            logs.append("[WARN] RustDesk 端口 21118 仍未监听，请检查日志")
        return final_ok, logs

    @classmethod
    def shutdown_only_rustdesk(cls) -> list[str]:
        """
        精准关闭本套件自己的 RustDesk 远控服务与进程。
        绝对不触碰 ToDesk (ToDesk_Service / ToDesk.exe)、向日葵 (SunloginService / SunloginClient.exe) 或其他软件。
        """
        logs: list[str] = []
        if platform.system() != "Windows":
            return logs
        if cls.check_windows_service("RustDesk") in ("Running", "StartPending"):
            subprocess.run(["sc", "stop", "RustDesk"], capture_output=True, creationflags=NO_WIN, timeout=10)
            logs.append("[STOP] 已停止 RustDesk 系统服务")
        # 仅精准结束 rustdesk.exe 进程（不会影响 ToDesk / Sunlogin）
        subprocess.run(
            ["taskkill", "/F", "/IM", "rustdesk.exe"],
            capture_output=True, creationflags=NO_WIN, timeout=10,
        )
        logs.append("[STOP] 已结束 RustDesk 后台进程（ToDesk/向日葵等第三方软件不受任何影响）")
        return logs

    @staticmethod
    def toggle_virtual_display(project_dir: Path, action: str = "toggle") -> tuple[bool, str]:
        script = project_dir / "scripts" / "vdisplay_ctl.ps1"
        if not script.is_file():
            return False, f"未找到虚拟屏脚本: {script}"
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Action", action],
            capture_output=True, text=True, encoding="gbk", errors="replace", creationflags=NO_WIN, timeout=20,
        )
        out = (res.stdout or res.stderr or "").strip()
        return res.returncode == 0, out or f"虚拟屏操作完成 ({action})"


ENGINE_REGISTRY: dict[str, type[RemoteEngine]] = {
    "rustdesk": RustDeskEngine,
}
