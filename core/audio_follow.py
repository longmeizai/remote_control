# -*- coding: utf-8 -*-
"""
Windows 默认音频输出跟随守护 (AudioFollowGuardian)
解决 RustDesk 1.5.x 已知限制 (#17532): 远控会话建立后音频流锁定在旧输出设备，
中途连接/断开蓝牙耳机 (如 M47) 或切换扬声器时不会跟随系统切换。

实现原理 (零第三方依赖、零黑框闪烁):
  1. 纯 ctypes COM (IMMDeviceEnumerator) 每秒轮询当前默认播放设备 ID，不启动任何子进程
  2. 检测到设备切换后防抖等待 3 秒 (避开蓝牙 HFP -> Stereo 连续跳变)
  3. 仅在存在出站 RustDesk 远控窗口 (--connect <target>) 时，关闭旧客户端并自动重连
  4. 内置最小冷却间隔 (12秒) 与失败保护，绝不触碰 --service / --tray / ToDesk / 向日葵
"""

import ctypes
from ctypes import wintypes
import os
import platform
import re
import subprocess
import threading
import time
from typing import Callable

if platform.system() == "Windows":
    import winreg


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _make_guid(s: str) -> _GUID:
    parts = s.strip("{}").split("-")
    d1 = int(parts[0], 16)
    d2 = int(parts[1], 16)
    d3 = int(parts[2], 16)
    d4_hex = parts[3] + parts[4]
    d4 = (ctypes.c_ubyte * 8)(*[int(d4_hex[i:i + 2], 16) for i in range(0, 16, 2)])
    return _GUID(d1, d2, d3, d4)


CLSID_MMDeviceEnumerator = _make_guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
IID_IMMDeviceEnumerator = _make_guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
CLSCTX_ALL = 23


def get_default_render_device() -> tuple[str, str]:
    """返回 (device_id, friendly_name)。纯内存 COM 查询，零子进程、零闪烁。"""
    if platform.system() != "Windows":
        return "", ""
    ole32 = ctypes.windll.ole32
    ole32.CoInitialize(None)
    enum_ptr = ctypes.c_void_p()
    dev_ptr = ctypes.c_void_p()
    id_ptr = ctypes.c_wchar_p()
    try:
        hr = ole32.CoCreateInstance(
            ctypes.byref(CLSID_MMDeviceEnumerator),
            None,
            CLSCTX_ALL,
            ctypes.byref(IID_IMMDeviceEnumerator),
            ctypes.byref(enum_ptr),
        )
        if hr != 0 or not enum_ptr.value:
            return "", ""

        # IMMDeviceEnumerator vtable[4] = GetDefaultAudioEndpoint(this, dataFlow, role, ppEndpoint)
        vtable_enum = ctypes.cast(
            ctypes.cast(enum_ptr, ctypes.POINTER(ctypes.c_void_p))[0],
            ctypes.POINTER(ctypes.c_void_p),
        )
        get_default_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)
        )(vtable_enum[4])
        hr = get_default_fn(enum_ptr, 0, 1, ctypes.byref(dev_ptr))  # eRender=0, eMultimedia=1
        if hr != 0 or not dev_ptr.value:
            return "", ""

        # IMMDevice vtable[5] = GetId(this, ppstrId)
        vtable_dev = ctypes.cast(
            ctypes.cast(dev_ptr, ctypes.POINTER(ctypes.c_void_p))[0],
            ctypes.POINTER(ctypes.c_void_p),
        )
        get_id_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)
        )(vtable_dev[5])
        hr = get_id_fn(dev_ptr, ctypes.byref(id_ptr))
        if hr != 0 or not id_ptr.value:
            return "", ""
        dev_id = id_ptr.value
        name = _lookup_device_friendly_name(dev_id)
        return dev_id, name
    except Exception:
        return "", ""
    finally:
        if id_ptr.value:
            ole32.CoTaskMemFree(id_ptr)
        for ptr in (dev_ptr, enum_ptr):
            if ptr.value:
                try:
                    vt = ctypes.cast(
                        ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0],
                        ctypes.POINTER(ctypes.c_void_p),
                    )
                    ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])(ptr)
                except Exception:
                    pass
        ole32.CoUninitialize()


def _lookup_device_friendly_name(dev_id: str) -> str:
    """从注册表读取音频设备友好名称 (如 '耳机 (M47 Stereo)')"""
    try:
        m = re.search(r"(\{[0-9a-fA-F\-]+\})$", dev_id)
        if not m:
            return dev_id
        guid = m.group(1)
        reg_path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render\{guid}\Properties"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path) as pk:
            short_name = ""
            desc = ""
            try:
                short_name = str(winreg.QueryValueEx(pk, "{a45c254e-df1c-4efd-8020-67d146a850e0},2")[0])
            except OSError:
                pass
            try:
                desc = str(winreg.QueryValueEx(pk, "{b3f8fa53-0004-438e-9003-51a46e139bfc},6")[0])
            except OSError:
                pass
            if short_name and desc and short_name not in desc:
                return f"{short_name} ({desc})"
            return desc or short_name or guid
    except Exception:
        return dev_id


def _hidden_subprocess_kwargs() -> dict:
    if platform.system() != "Windows":
        return {}
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    return {"creationflags": subprocess.CREATE_NO_WINDOW, "startupinfo": si}


def find_outbound_rustdesk_sessions() -> list[tuple[int, str, str]]:
    """
    仅查找当前由本机发起的出站 RustDesk 远控会话 (--connect <target>)。
    返回 [(pid, exe_path, target), ...]。绝不匹配 --service / --tray / --cm。
    """
    if platform.system() != "Windows":
        return []
    ps = (
        "Get-CimInstance Win32_Process -Filter \"Name='rustdesk.exe'\" | "
        "ForEach-Object { \"$($_.ProcessId)|||$($_.ExecutablePath)|||$($_.CommandLine)\" }"
    )
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=5, **_hidden_subprocess_kwargs(),
        )
    except Exception:
        return []

    sessions: list[tuple[int, str, str]] = []
    for line in res.stdout.splitlines():
        if "|||" not in line:
            continue
        parts = line.split("|||", 2)
        if len(parts) != 3:
            continue
        pid_s, exe_path, cmdline = parts[0].strip(), parts[1].strip(), parts[2].strip()
        if not pid_s.isdigit():
            continue
        # 严格只匹配出站 --connect 会话
        m = re.search(r"--connect\s+\"?([^\s\"]+)\"?", cmdline, re.IGNORECASE)
        if m:
            sessions.append((int(pid_s), exe_path, m.group(1)))
    return sessions


class AudioFollowGuardian:
    """后台监听默认播放设备变化，稳定 3 秒后自动重连出站 RustDesk 会话以跟随音频输出。"""

    def __init__(
        self,
        get_rustdesk_exe: Callable[[], str],
        is_enabled: Callable[[], bool],
        on_log: Callable[[str], None] | None = None,
        on_notify: Callable[[str, str], None] | None = None,
        poll_interval: float = 1.0,
        stabilize_seconds: float = 3.0,
        cooldown_seconds: float = 12.0,
    ):
        self.get_rustdesk_exe = get_rustdesk_exe
        self.is_enabled = is_enabled
        self.on_log = on_log or (lambda _m: None)
        self.on_notify = on_notify or (lambda _t, _m: None)
        self.poll_interval = poll_interval
        self.stabilize_seconds = stabilize_seconds
        self.cooldown_seconds = cooldown_seconds

        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_device_id: str = ""
        self._last_reconnect_ts: float = 0.0
        self._consecutive_failures: int = 0

    def start(self) -> None:
        if platform.system() != "Windows":
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        dev_id, dev_name = get_default_render_device()
        self._last_device_id = dev_id
        if dev_name:
            self.on_log(f"[AUDIO] 音频跟随守护已启动，当前默认输出：「{dev_name}」\n")

        pending_id = ""
        pending_name = ""
        pending_since = 0.0

        while not self._stop.wait(self.poll_interval):
            if not self.is_enabled():
                pending_id = ""
                continue

            cur_id, cur_name = get_default_render_device()
            if not cur_id:
                continue

            if cur_id != self._last_device_id:
                if cur_id != pending_id:
                    pending_id = cur_id
                    pending_name = cur_name
                    pending_since = time.monotonic()
                    continue
                # 已保持稳定超过 stabilize_seconds (默认 3 秒，避开蓝牙 HFP -> Stereo 连续跳变)
                if (time.monotonic() - pending_since) >= self.stabilize_seconds:
                    self._last_device_id = pending_id
                    final_name = pending_name or pending_id
                    pending_id = ""
                    self._handle_device_switched(final_name)
            else:
                pending_id = ""

    def _handle_device_switched(self, new_device_name: str) -> None:
        now = time.monotonic()
        if (now - self._last_reconnect_ts) < self.cooldown_seconds:
            return
        if self._consecutive_failures >= 3:
            return

        sessions = find_outbound_rustdesk_sessions()
        if not sessions:
            return

        fallback_exe = self.get_rustdesk_exe()
        reconnected: list[str] = []
        try:
            for pid, exe_path, target in sessions:
                use_exe = exe_path if (exe_path and os.path.isfile(exe_path)) else fallback_exe
                if not use_exe or not os.path.isfile(use_exe):
                    continue
                subprocess.run(
                    ["taskkill", "/F", "/PID", str(pid)],
                    capture_output=True, timeout=5, **_hidden_subprocess_kwargs(),
                )
                time.sleep(0.8)
                env = dict(os.environ)
                env["ANGLE_DEFAULT_PLATFORM"] = "warp"
                subprocess.Popen([use_exe, "--connect", target], env=env)
                reconnected.append(target)

            if reconnected:
                self._last_reconnect_ts = time.monotonic()
                self._consecutive_failures = 0
                targets_str = ", ".join(reconnected)
                msg = f"默认输出已切换到「{new_device_name}」，已自动重连远控 ({targets_str}) 让声音跟随。"
                self.on_log(f"[AUDIO] {msg}\n")
                self.on_notify("音频输出已切换", msg)
        except Exception as e:
            self._consecutive_failures += 1
            self.on_log(f"[AUDIO] 自动重连失败: {e}\n")
