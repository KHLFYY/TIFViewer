"""Local communication for dragging pages between viewer instances."""

import ctypes
import json
import os
from pathlib import Path
import socket
import tempfile
import time
import uuid

from PySide6.QtCore import QPoint, QTimer
from PySide6.QtNetwork import QHostAddress, QTcpServer


def window_at(point):
    if os.name != "nt":
        return 0
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    hwnd = user32.WindowFromPoint(wintypes.POINT(point.x(), point.y()))
    return int(user32.GetAncestor(hwnd, 2) or 0)


class PageDragBridge:
    def __init__(self, window, view, get_pages, receive_pages):
        self.window = window
        self.view = view
        self.get_pages = get_pages
        self.receive_pages = receive_pages
        self.token = uuid.uuid4().hex
        self.directory = Path(tempfile.gettempdir()) / "TIFViewer-drag"
        self.directory.mkdir(exist_ok=True)
        self.registry = self.directory / (self.token + ".json")
        self.server = QTcpServer(window)
        self.buffers = {}
        self.peer = None
        self.last_hover = 0
        self.feedback_timer = QTimer(window)
        self.feedback_timer.setSingleShot(True)
        self.feedback_timer.setInterval(700)
        self.feedback_timer.timeout.connect(self.clear_feedback)
        self.server.newConnection.connect(self._accept)
        if not self.server.listen(QHostAddress.SpecialAddress.LocalHost, 0):
            raise RuntimeError("无法启动本地页面拖放服务。")
        self.registry.write_text(json.dumps({
            "port": self.server.serverPort(),
            "hwnd": int(window.winId()),
            "token": self.token,
        }), encoding="utf-8")

    def close(self):
        self.leave()
        self.feedback_timer.stop()
        self.server.close()
        self.registry.unlink(missing_ok=True)

    def _accept(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            self.buffers[sock] = bytearray()
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(lambda s=sock: self._discard(s))
            if sock.bytesAvailable():
                self._read(sock)

    def _discard(self, sock):
        self.buffers.pop(sock, None)
        sock.deleteLater()

    def _read(self, sock):
        data = self.buffers.get(sock)
        if data is None:
            return
        data.extend(bytes(sock.readAll()))
        if len(data) > 1024 * 1024:
            sock.abort()
            return
        if b"\n" not in data:
            return
        try:
            message = json.loads(data.split(b"\n", 1)[0])
            if message.get("token") != self.token:
                return
            kind = message.get("kind")
            if kind == "leave":
                self.clear_feedback()
                return
            point = QPoint(int(message["x"]), int(message["y"]))
            pos = self.view.viewport().mapFromGlobal(point)
            if not self.view.viewport().rect().contains(pos) or not self.view.isEnabled():
                self.clear_feedback()
                return
            boundary = self.view._insertion_row(pos)
            if kind == "hover":
                self.view._drop_row = boundary
                self.view.viewport().update()
                self.feedback_timer.start()
            elif kind == "drop":
                self.clear_feedback()
                self.receive_pages(message["pages"], boundary)
        except (ValueError, KeyError, TypeError):
            self.clear_feedback()
        finally:
            sock.disconnectFromHost()

    def clear_feedback(self):
        self.feedback_timer.stop()
        self.view._drop_row = None
        self.view.viewport().update()

    def _target(self, point):
        hwnd = window_at(point)
        if not hwnd or hwnd == int(self.window.winId()):
            return None
        for path in self.directory.glob("*.json"):
            if path == self.registry:
                continue
            try:
                entry = json.loads(path.read_text(encoding="utf-8"))
                if entry["hwnd"] == hwnd:
                    return entry
            except (OSError, ValueError, KeyError):
                continue
        return None

    @staticmethod
    def _send(peer, kind, point=None, pages=None):
        if not peer:
            return False
        message = {"token": peer["token"], "kind": kind}
        if point is not None:
            message.update(x=point.x(), y=point.y())
        if pages is not None:
            message["pages"] = pages
        try:
            with socket.create_connection(("127.0.0.1", int(peer["port"])), timeout=0.1) as conn:
                conn.sendall(json.dumps(message).encode("utf-8") + b"\n")
            return True
        except (OSError, ValueError, KeyError):
            return False

    def hover(self, point):
        now = time.monotonic()
        if now - self.last_hover < 0.06:
            return
        self.last_hover = now
        target = self._target(point)
        if target != self.peer:
            self.leave()
            self.peer = target
        if target:
            self._send(target, "hover", point)

    def leave(self):
        if self.peer:
            self._send(self.peer, "leave")
            self.peer = None

    def drop(self, point, rows):
        target = self._target(point)
        pages = self.get_pages(rows)
        if target and pages:
            self._send(target, "drop", point, pages)
        self.leave()
