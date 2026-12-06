"""悬浮球：agent 模式的"在场形态"。

一个 84px 的玻璃球，两只光点眼。不抢焦点、可拖动、点一下回到主窗口。
表情是参数化的（眼形 / 视线 / 开合 / 色调），不做逐帧图片。
"""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QPoint, QRect, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget

from . import theme

SIZE = 96
BALL = 40  # 半径
TICK_MS = 33

ALLOW_QSS = theme.ALLOW_BUTTON_QSS
DENY_QSS = theme.DENY_BUTTON_QSS


class BubbleWindow(QWidget):
    """球上方的小气泡：显示"正在做什么"，或者请求一次许可。"""

    answered = Signal(bool)

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        self.title = QLabel("", self)
        self.title.setMaximumWidth(252)
        self.title.setWordWrap(True)
        self.title.setStyleSheet(
            f"color: {theme.TEXT0}; font-family: {theme.FONT_STACK}; font-size: 12px;"
        )
        self.detail = QLabel("", self)
        self.detail.setStyleSheet(
            f"color: {theme.TEXT1}; font-family: {theme.FONT_STACK}; font-size: 10px;"
        )
        self.detail.setWordWrap(True)
        self.detail.setMaximumWidth(252)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 11, 15, 11)
        layout.setSpacing(2)
        layout.addWidget(self.title)
        layout.addWidget(self.detail)

        # 许可行：平时藏起来，只有要确认时才出现
        self.actions = QWidget(self)
        row = QHBoxLayout(self.actions)
        row.setContentsMargins(0, 8, 0, 0)
        row.setSpacing(6)
        row.addStretch(1)
        self.deny_btn = QPushButton("拒绝", self.actions)
        self.deny_btn.setCursor(Qt.PointingHandCursor)
        self.deny_btn.setStyleSheet(DENY_QSS)
        self.deny_btn.clicked.connect(lambda: self._answer(False))
        self.allow_btn = QPushButton("允许", self.actions)
        self.allow_btn.setCursor(Qt.PointingHandCursor)
        self.allow_btn.setStyleSheet(ALLOW_QSS)
        self.allow_btn.clicked.connect(lambda: self._answer(True))
        row.addWidget(self.deny_btn)
        row.addWidget(self.allow_btn)
        layout.addWidget(self.actions)
        self.actions.hide()

        self._pending = False
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = self.rect().adjusted(1, 1, -1, -1)
        painter.setBrush(QColor(theme.PANEL))
        painter.setPen(QPen(QColor(theme.DANGER if self._pending else theme.LINE), 1))
        painter.drawRoundedRect(rect, 12, 12)

    def show_message(self, title: str, detail: str = "", anchor: QWidget | None = None) -> None:
        self._pending = False
        self.actions.hide()
        self.title.setText(title)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        self._place(anchor)
        self._hide_timer.start(6000)

    def show_confirm(self, title: str, detail: str = "", anchor: QWidget | None = None) -> None:
        self._hide_timer.stop()  # 等用户决定，不能自己消失
        self._pending = True
        self.title.setText(title)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        self.actions.show()
        self._place(anchor)

    def finish(self) -> None:
        """外部取消（比如任务结束了）时收起来，不再等。"""
        if self._pending:
            self._pending = False
            self.answered.emit(False)
        self.actions.hide()
        self.hide()

    def _answer(self, allowed: bool) -> None:
        if not self._pending:
            return
        self._pending = False
        self.actions.hide()
        self.hide()
        self.answered.emit(allowed)

    def _place(self, anchor: QWidget | None) -> None:
        self.adjustSize()
        if anchor is not None:
            geo = anchor.frameGeometry()
            self.move(
                geo.right() - self.width(),
                max(0, geo.top() - self.height() - 10),
            )
        self.show()
        self.raise_()

    def hideEvent(self, event) -> None:  # noqa: N802
        # 被拖走、被打断也算拒绝，否则 worker 要白等到超时
        if self._pending:
            self._pending = False
            self.answered.emit(False)
        super().hideEvent(event)


class OrbWindow(QWidget):
    clicked = Signal()
    quit_requested = Signal()
    confirm_answered = Signal(bool)

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.FramelessWindowHint
            | Qt.Tool
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFixedSize(SIZE, SIZE)

        self._state = "idle"
        self._clock = 0.0
        self._blink_countdown = 3.0
        self._eye_open = 1.0
        self._dragging = False
        self._drag_offset = QPoint()
        self._press_pos = QPoint()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(TICK_MS)

        self._bubble = BubbleWindow()
        self._bubble.answered.connect(self._on_answered)

    # ---------- 状态 ----------

    def set_state(self, state: str) -> None:
        self._state = state
        self.update()

    def bubble(self, title: str, detail: str = "") -> None:
        self._bubble.show_message(title, detail, self)

    def ask_confirm(self, name: str, detail: str = "") -> None:
        """在球上方要一次许可。结果走 confirm_answered。"""
        self._bubble.show_confirm(f"允许我执行 {name}？", detail, self)

    def cancel_confirm(self) -> None:
        self._bubble.finish()

    def _on_answered(self, allowed: bool) -> None:
        self.set_state("acting" if allowed else "idle")
        self.confirm_answered.emit(allowed)

    # ---------- 动画 ----------

    def _tick(self) -> None:
        self._clock += TICK_MS / 1000.0

        # 随机眨眼：每 3-8 秒一次，持续 0.14 秒
        self._blink_countdown -= TICK_MS / 1000.0
        if self._blink_countdown <= 0:
            self._eye_open = 0.12
            self._blink_countdown = random.uniform(3.0, 8.0)
        elif self._eye_open < 1.0:
            self._eye_open = min(1.0, self._eye_open + 0.16)

        self.update()

    # ---------- 绘制 ----------

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        cx = cy = SIZE / 2
        r = BALL

        accent = QColor(theme.DANGER) if self._state == "error" else QColor(theme.ACCENT)
        dim = 0.35 if self._state == "sleepy" else 1.0

        # 外发光
        glow = QRadialGradient(cx, cy, SIZE / 2 - 2)
        glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(38 * dim)))
        glow.setColorAt(0.6, QColor(accent.red(), accent.green(), accent.blue(), int(14 * dim)))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(2, 2, SIZE - 4, SIZE - 4)

        # 球体
        body = QRadialGradient(cx - r * 0.35, cy - r * 0.45, r * 1.9)
        body.setColorAt(0.0, QColor(theme.BUBBLE))
        body.setColorAt(1.0, QColor(theme.BG))
        painter.setBrush(body)
        painter.drawEllipse(cx - r, cy - r, r * 2, r * 2)

        # 内部极光（裁剪在球内）
        clip = QPainterPath()
        clip.addEllipse(cx - r, cy - r, r * 2, r * 2)
        painter.setClipPath(clip)
        self._aurora(painter, cx, cy, r, accent, dim)
        painter.setClipping(False)

        # 玻璃高光：左上角一块很淡的白，球体立刻有"材质"而不是一块暗色圆
        painter.setClipPath(clip)
        spec = QRadialGradient(cx - r * 0.34, cy - r * 0.46, r * 0.62)
        spec.setColorAt(0.0, QColor(255, 255, 255, int(30 * dim)))
        spec.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(spec)
        painter.drawEllipse(
            int(cx - r * 0.96), int(cy - r * 1.08), int(r * 1.24), int(r * 1.24)
        )
        painter.setClipping(False)

        # 边缘：一圈暗描边 + 左上亮弧 + 右下极淡的反光弧
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(46, 53, 64), 1.2))
        painter.drawEllipse(cx - r, cy - r, r * 2, r * 2)

        bright = QColor(accent)
        bright.setAlphaF(min(1.0, 0.55 * dim + 0.35))
        pen = QPen(bright, 1.8)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.drawArc(
            int(cx - r + 1), int(cy - r + 1), int(r * 2 - 2), int(r * 2 - 2),
            145 * 16, 175 * 16,
        )

        faint = QColor(accent)
        faint.setAlphaF(0.20 * dim)
        pen2 = QPen(faint, 1.2)
        pen2.setCapStyle(Qt.RoundCap)
        painter.setPen(pen2)
        painter.drawArc(
            int(cx - r + 2), int(cy - r + 2), int(r * 2 - 4), int(r * 2 - 4),
            330 * 16, 70 * 16,
        )

        self._eyes(painter, cx, cy, r, accent, dim)

    def _aurora(self, painter: QPainter, cx: float, cy: float, r: float,
                accent: QColor, dim: float) -> None:
        drift = math.sin(self._clock * 0.5) * r * 0.08
        for dx, dy, radius, color, alpha in (
            (-r * 0.35 + drift, -r * 0.40, r * 0.90, QColor(60, 190, 170), 120),
            (r * 0.28, r * 0.22, r * 0.80, QColor(85, 110, 215), 92),
        ):
            g = QRadialGradient(cx + dx, cy + dy, radius)
            g.setColorAt(0.0, QColor(color.red(), color.green(), color.blue(), int(alpha * dim)))
            g.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setBrush(g)
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(
                int(cx + dx - radius), int(cy + dy - radius), int(radius * 2), int(radius * 2)
            )

    def _eyes(self, painter: QPainter, cx: float, cy: float, r: float,
              accent: QColor, dim: float) -> None:
        ex, ey = r * 0.34, -r * 0.06
        ew, eh = r * 0.115, r * 0.165 * self._eye_open
        gaze = QPoint(0, 0)
        if self._state == "thinking":
            gaze = QPoint(int(r * 0.06), int(-r * 0.08))

        ink = QColor(accent)
        ink.setAlphaF(min(1.0, 0.55 + 0.45 * dim))

        # 眼睛后面垫一层很淡的光：小球的"眼神"才不是两颗贴纸上的圆点
        for sgn in (-1.1, 1.1):
            gx = cx + sgn * ex
            halo = QRadialGradient(gx, cy + ey, max(ew, eh) * 3.6)
            halo.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(46 * dim)))
            halo.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            painter.setPen(Qt.NoPen)
            painter.setBrush(halo)
            radius = max(ew, eh) * 3.6
            painter.drawEllipse(int(gx - radius), int(cy + ey - radius),
                                int(radius * 2), int(radius * 2))

        painter.setPen(Qt.NoPen)
        painter.setBrush(ink)

        if self._state == "happy":
            pen = QPen(ink, max(1.6, r * 0.05))
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            for sgn in (-1, 1):
                x = cx + sgn * ex
                painter.drawArc(
                    int(x - ew * 1.5), int(cy + ey - eh * 0.5),
                    int(ew * 3), int(eh * 1.6), 200 * 16, 140 * 16,
                )
            return

        if self._state in ("sleepy", "error"):
            pen = QPen(ink, max(1.4, r * 0.045))
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            for sgn in (-1, 1):
                x = cx + sgn * ex
                painter.drawLine(
                    int(x - ew * 1.2), int(cy + ey), int(x + ew * 1.2), int(cy + ey)
                )
            return

        scale = 0.86 if self._state == "thinking" else 1.0
        half_w = ew * scale
        half_h = eh * scale
        corner = min(half_w, half_h)
        painter.setBrush(ink)
        for sgn in (-1, 1):
            x = cx + sgn * ex + gaze.x()
            y = cy + ey + gaze.y()
            painter.drawRoundedRect(
                QRectF(x - half_w, y - half_h, half_w * 2, half_h * 2),
                corner, corner,
            )

    # ---------- 交互 ----------

    def show_at_edge(self) -> None:
        screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        self.move(area.right() - SIZE - 24, area.center().y() - SIZE // 2)
        self.show()
        self.raise_()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._dragging = False
            self._press_pos = event.globalPosition().toPoint()
            self._drag_offset = self._press_pos - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.LeftButton:
            delta = event.globalPosition().toPoint() - self._press_pos
            if abs(delta.x()) + abs(delta.y()) > 4:
                self._dragging = True
            if self._dragging:
                self.move(event.globalPosition().toPoint() - self._drag_offset)
                self._bubble.hide()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and not self._dragging:
            self.clicked.emit()
        self._dragging = False
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        menu.setStyleSheet(theme.MENU_QSS)
        menu.addAction("打开主窗口", self.clicked.emit)
        menu.addSeparator()
        menu.addAction("退出", self.quit_requested.emit)
        menu.exec(event.globalPos())

    def closeEvent(self, event) -> None:  # noqa: N802
        self._bubble.close()
        super().closeEvent(event)
