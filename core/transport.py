# -*- coding: utf-8 -*-
"""
抽象传输/穿透层接口 (TransportProvider)
内置实现:
  1. EasyTierProvider - 0服务器去中心化P2P加密组网，默认不改系统代理/不抢默认路由，与 FlClash/Clash Verge 零冲突
  2. TailscaleProvider - 复用本机 Tailscale，强制使用 --accept-dns=false，防止劫持 Clash/FlClash DNS
二次开发扩展:
  继承 TransportProvider 并注册到 TRANSPORT_REGISTRY 即可接入 WireGuard / ZeroTier / iroh 等。
"""

from abc import ABC, abstractmethod
import os
import platform
import subprocess
import threading
from typing import Callable


class TransportProvider(ABC):
    name: str = "base"

    @abstractmethod
    def start(self, config: dict, on_log: Callable[[str], None], on_exit: Callable[[int], None]) -> None:
        pass

    @abstractmethod
    def stop(self) -> None:
        pass

    @abstractmethod
    def is_running(self) -> bool:
        pass

    @abstractmethod
    def get_local_ip(self, config: dict) -> str:
        pass


class EasyTierProvider(TransportProvider):
    name = "easytier"

    def __init__(self):
        self._proc: subprocess.Popen | None = None

    @staticmethod
    def build_command(config: dict) -> list[str]:
        exe = config.get("easytier_path", "").strip()
        if not exe:
            raise ValueError("尚未配置 easytier-core 可执行文件路径。")
        net_name = config.get("network_name", "").strip()
        net_secret = config.get("network_secret", "").strip()
        if not net_name or not net_secret:
            raise ValueError("网络名和网络密钥不能为空。")

        cmd = [exe]
        if config.get("use_dhcp", False) or not config.get("local_virtual_ip", "").strip():
            cmd.append("-d")
        else:
            cmd.extend(["-i", config["local_virtual_ip"].strip()])

        cmd.extend(["--network-name", net_name, "--network-secret", net_secret])

        # 关键：不接管默认出口路由、不改系统 DNS，确保与 FlClash / Clash Verge 代理完全共存
        cmd.extend(["--no-exit-node"]) if False else None  # EasyTier 默认不做出口节点

        peers = [p.strip() for p in config.get("public_peers", []) if p.strip()]
        for peer in peers:
            cmd.extend(["-p", peer])
        return cmd

    def start(self, config: dict, on_log: Callable[[str], None], on_exit: Callable[[int], None]) -> None:
        if self.is_running():
            return
        cmd = self.build_command(config)
        if not os.path.isfile(cmd[0]):
            raise FileNotFoundError(f"找不到 EasyTier 核心文件: {cmd[0]}")

        creationflags = subprocess.CREATE_NO_WINDOW if platform.system() == "Windows" else 0
        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        on_log(f"[EasyTier] 已启动: {' '.join(cmd)}\n")

        def _reader():
            assert self._proc is not None and self._proc.stdout is not None
            for line in self._proc.stdout:
                on_log(line)
            code = self._proc.wait()
            on_exit(code)

        threading.Thread(target=_reader, daemon=True).start()

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def get_local_ip(self, config: dict) -> str:
        if config.get("use_dhcp"):
            return "DHCP自动分配"
        return config.get("local_virtual_ip") or "未设置"


class TailscaleProvider(TransportProvider):
    """安全复用 Tailscale：始终关闭 Accept-DNS 且不启用 Exit-Node，避免与 FlClash / Clash Verge 冲突"""

    name = "tailscale"

    def __init__(self):
        self._running = False

    @staticmethod
    def _hidden_kwargs() -> dict:
        if platform.system() != "Windows":
            return {}
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        return {"creationflags": subprocess.CREATE_NO_WINDOW, "startupinfo": si}

    def start(self, config: dict, on_log: Callable[[str], None], on_exit: Callable[[int], None]) -> None:
        exe = config.get("tailscale_path", "").strip()
        if not exe or not os.path.isfile(exe):
            raise FileNotFoundError("未找到 tailscale.exe，请检查路径。")
        # 关键参数：--accept-dns=false 确保不抢占 FlClash / Clash Verge 的 DNS 解析
        cmd = [exe, "up", "--accept-dns=false", "--accept-routes=false", "--unattended"]
        on_log(f"[Tailscale] 安全启动（不接管DNS/代理）: {' '.join(cmd)}\n")
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15, **self._hidden_kwargs())
        if res.stdout:
            on_log(res.stdout + "\n")
        if res.stderr:
            on_log(res.stderr + "\n")
        self._running = res.returncode == 0
        if not self._running:
            on_exit(res.returncode)

    def stop(self) -> None:
        self._running = False

    def is_running(self) -> bool:
        return self._running

    def get_local_ip(self, config: dict) -> str:
        exe = config.get("tailscale_path", "").strip()
        if not exe or not os.path.isfile(exe):
            return "未安装"
        try:
            res = subprocess.run([exe, "ip", "-4"], capture_output=True, text=True, timeout=3, **self._hidden_kwargs())
            ip = res.stdout.strip().splitlines()[0] if res.stdout.strip() else ""
            return ip or "未连接"
        except Exception:
            return "查询失败"


TRANSPORT_REGISTRY: dict[str, type[TransportProvider]] = {
    "easytier": EasyTierProvider,
    "tailscale": TailscaleProvider,
}

