"""单实例：同一台机器上只跑一个伊芙。

实现方式：Qt 的本地套接字（Windows 上是命名管道）。
- 第一个实例 `listen()` 成功，成为主实例；
- 后面启动的实例连得上，就发一句 `show`，然后自己退出；
- 主实例收到后把窗口唤出来（哪怕它正躲在后台）。

为什么不用注册表锁或 PID 文件：进程被杀时不会自动清理，会留下"假占用"。
本地套接字由系统在该进程退出时自动释放。
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

SERVER_NAME = "eve-single-instance"


class SingleInstance(QObject):
    # 另一个实例启动时发出：主实例应该把窗口亮出来
    activated = Signal()

    def __init__(self, name: str = SERVER_NAME, parent: QObject | None = None):
        super().__init__(parent)
        self._name = name
        self._server: QLocalServer | None = None

    def try_lock(self, timeout_ms: int = 400) -> bool:
        """成为主实例返回 True；已有实例在跑则通知它并返回 False。"""
        probe = QLocalSocket(self)
        probe.connectToServer(self._name)
        if probe.waitForConnected(timeout_ms):
            probe.write(b"show")
            probe.flush()
            probe.waitForBytesWritten(timeout_ms)
            probe.disconnectFromServer()
            probe.deleteLater()
            return False
        probe.abort()
        probe.deleteLater()

        # 上次异常退出可能留下套接字文件；listen 前清一下
        QLocalServer.removeServer(self._name)
        server = QLocalServer(self)
        server.newConnection.connect(self._on_new_connection)
        if not server.listen(self._name):
            # 拿不到监听：宁可当作主实例继续跑，也不要把自己挡在门外
            return True
        self._server = server
        return True

    def _on_new_connection(self) -> None:
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            try:
                sock.waitForReadyRead(300)
                data = bytes(sock.readAll())
                sock.disconnectFromServer()
                sock.deleteLater()
                if data.strip() in (b"show", b"", b"ping"):
                    self.activated.emit()
            except Exception:
                pass

    def release(self) -> None:
        if self._server is not None:
            try:
                self._server.close()
            except Exception:
                pass
            self._server = None
