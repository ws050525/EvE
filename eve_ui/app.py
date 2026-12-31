"""GUI 启动入口。"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from .main_window import ChatWindow
from .single_instance import SingleInstance


def main(argv: list[str] | None = None) -> int:
    raw = list(argv or sys.argv)
    # 开机自启动传 --background：不显示主窗口，只出悬浮球，静默待在后台
    background = any(a in {"--background", "--minimized"} for a in raw)
    cleaned = [a for a in raw if a not in {"--background", "--minimized"}]

    app = QApplication(cleaned)
    app.setApplicationName("EVE")
    app.setApplicationDisplayName("EVE")
    # 关掉主窗口只是躲到后台：没有可见窗口时也不能退出进程
    app.setQuitOnLastWindowClosed(False)

    # 单实例：已经有了就把那个唤到前台，自己退出
    instance = SingleInstance()
    if not instance.try_lock():
        return 0

    window = ChatWindow()
    if background:
        window.start_in_background()
    else:
        window.show()
    instance.activated.connect(window._show_main_window)
    app.aboutToQuit.connect(window.shutdown_agent)
    app.aboutToQuit.connect(instance.release)

    model = os.environ.get("EVE_MODEL")
    if model:
        delay = int(os.environ.get("EVE_MODEL_DELAY", "6000"))
        QTimer.singleShot(delay, lambda: window._bridge.set_model(model))

    mode = os.environ.get("EVE_MODE")
    if mode:
        delay = int(os.environ.get("EVE_MODE_DELAY", "1200"))
        QTimer.singleShot(delay, lambda: window._switch_mode(mode))

    demo = os.environ.get("EVE_DEMO")
    if demo:
        delay = int(os.environ.get("EVE_DEMO_DELAY", "2500"))
        QTimer.singleShot(delay, lambda: window.demo_send(demo))

    # 开发期：模拟一次工具许可，用来看确认气泡 / 卡片的样式（orb / card）
    demo_confirm = os.environ.get("EVE_DEMO_CONFIRM")
    if demo_confirm:
        delay = int(os.environ.get("EVE_DEMO_CONFIRM_DELAY", "3000"))

        def fire_confirm() -> None:
            # 签名是 (tid, name, args)：要带上是哪个任务在请求许可
            tid = window._active_id
            if demo_confirm == "orb":
                window._collapse_to_orb()
                QTimer.singleShot(
                    400,
                    lambda: window._on_confirm_required(
                        tid, "app_launch", {"target": "微信"}
                    ),
                )
            else:
                window._on_confirm_required(tid, "app_launch", {"target": "微信"})

        QTimer.singleShot(delay, fire_confirm)

    # 开发期：窗口自身截图后退出，用于把界面图放进文档
    shot = os.environ.get("EVE_SHOT")
    if shot:
        delay = int(os.environ.get("EVE_SHOT_DELAY", "6000"))

        def capture() -> None:
            window.grab().save(shot)
            app.quit()

        QTimer.singleShot(delay, capture)

    # 开发期：整屏截图（主窗收起成悬浮球时，只能截屏幕）
    shot_screen = os.environ.get("EVE_SHOT_SCREEN")
    if shot_screen:
        delay = int(os.environ.get("EVE_SHOT_DELAY", "6000"))

        def capture_screen() -> None:
            screen = app.primaryScreen()
            if screen is not None:
                screen.grabWindow(0).save(shot_screen)
            app.quit()

        QTimer.singleShot(delay, capture_screen)

    # 开发期：单独截悬浮球（含气泡）
    shot_orb = os.environ.get("EVE_SHOT_ORB")
    if shot_orb:
        delay = int(os.environ.get("EVE_SHOT_DELAY", "6000"))

        def capture_orb() -> None:
            orb = getattr(window, "_orb", None)
            if orb is not None and orb.isVisible():
                orb.grab().save(shot_orb)
            app.quit()

        QTimer.singleShot(delay, capture_orb)

    return app.exec()
