# -*- coding: utf-8 -*-
"""
本地 HTTP JSON 二次开发扩展接口 (LocalControlAPI)
默认仅监听 127.0.0.1:17890（安全不暴露公网），供 WorkBuddy / AI Agent / Web 面板 / 自动化脚本调用：
  GET  /api/status          -> 获取当前穿透状态、虚拟IP、配置版本
  GET  /api/devices         -> 获取所有设备列表
  GET  /api/render/diagnose -> 运行 SolidWorks/FlClash 渲染与双显卡诊断
  POST /api/connect         -> Body: {"ip": "10.144.144.20", "port": 21118, "mode": "desktop"}
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from typing import Callable


class LocalControlAPI:
    def __init__(
        self,
        port: int,
        get_status_fn: Callable[[], dict],
        get_devices_fn: Callable[[], list],
        connect_fn: Callable[[str, int, str], None],
        diagnose_fn: Callable[[], dict],
    ):
        self.port = int(port)
        self.get_status_fn = get_status_fn
        self.get_devices_fn = get_devices_fn
        self.connect_fn = connect_fn
        self.diagnose_fn = diagnose_fn
        self._server: ThreadingHTTPServer | None = None

    def start(self) -> None:
        api = self

        class Handler(BaseHTTPRequestHandler):
            def _send_json(self, code: int, payload: dict):
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/api/status":
                    self._send_json(200, api.get_status_fn())
                elif self.path == "/api/devices":
                    self._send_json(200, {"devices": api.get_devices_fn()})
                elif self.path == "/api/render/diagnose":
                    self._send_json(200, api.diagnose_fn())
                else:
                    self._send_json(404, {"error": "unknown endpoint"})

            def do_POST(self):
                if self.path == "/api/connect":
                    length = int(self.headers.get("Content-Length", 0))
                    raw = self.rfile.read(length).decode("utf-8", errors="replace")
                    try:
                        data = json.loads(raw)
                        api.connect_fn(data["ip"], int(data.get("port", 21118)), data.get("mode", "desktop"))
                        self._send_json(200, {"ok": True})
                    except Exception as e:
                        self._send_json(400, {"ok": False, "error": str(e)})
                else:
                    self._send_json(404, {"error": "unknown endpoint"})

            def log_message(self, format, *args):
                pass

        try:
            self._server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
            threading.Thread(target=self._server.serve_forever, daemon=True).start()
        except OSError:
            self._server = None

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
