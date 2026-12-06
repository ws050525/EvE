"""伊芙的"脸"：一颗会看你的球。

这里只画，不管窗口——悬浮球（`orb.py`）和空态大球共用同一份画法，
所以两处永远不会长得不一样。

尺寸全部按传入的 `size` 等比缩放：96px 的悬浮球和 240px 的首页大球，
除了细节多少不同，比例完全一致。
"""

from __future__ import annotations

import math
import random

from PySide6.QtCore import Property, QPoint, QPointF, QRectF, QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from . import theme

TICK_MS = 33


def draw_orb(
    painter: QPainter,
    size: float,
    *,
    state: str = "idle",
    clock: float = 0.0,
    eye_open: float = 1.0,
    gaze: QPointF | None = None,
    hover: float = 0.0,
    ripple: float = -1.0,
) -> None:
    """画一颗球。`size` 是控件边长，球体半径按它的 0.42 取。"""
    accent = QColor(theme.DANGER) if state == "error" else QColor(theme.ACCENT)
    dim = 0.35 if state == "sleepy" else 1.0
    cx = cy = size / 2.0
    r = size * 0.42
    # 悬停时整体亮一点、眼睛大一点：这就是"它在看你"的反馈
    boost = 1.0 + 0.28 * hover
    gz = gaze or QPointF(0.0, 0.0)
    # 画布越大，内部极光越收：小图需要亮才看得清，大图太亮就成灯泡了
    glass = 0.78 if size >= 150 else 1.0
    # 静止时极轻的上下浮动，让人知道它"活着"
    cy += math.sin(clock * 1.05) * r * 0.016

    # 外发光
    glow_radius = size / 2.0 - 2
    glow = QRadialGradient(cx, cy, glow_radius)
    glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(),
                                int((38 + 20 * hover) * dim)))
    glow.setColorAt(0.6, QColor(accent.red(), accent.green(), accent.blue(),
                                int((14 + 10 * hover) * dim)))
    glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.setPen(Qt.NoPen)
    painter.setBrush(glow)
    painter.drawEllipse(2, 2, int(size - 4), int(size - 4))

    # 球体
    body = QRadialGradient(cx - r * 0.35, cy - r * 0.45, r * 1.9)
    body.setColorAt(0.0, QColor(theme.BUBBLE))
    body.setColorAt(1.0, QColor(theme.BG))
    painter.setPen(Qt.NoPen)
    painter.setBrush(body)
    painter.drawEllipse(QPointF(cx, cy), r, r)

    clip = QPainterPath()
    clip.addEllipse(QPointF(cx, cy), r, r)
    painter.setClipPath(clip)

    # 内部极光
    drift = math.sin(clock * 0.5) * r * 0.08
    for dx, dy, radius, color, alpha in (
        (-r * 0.35 + drift, -r * 0.40, r * 0.90, QColor(60, 190, 170), 120),
        (r * 0.28, r * 0.22, r * 0.80, QColor(85, 110, 215), 92),
    ):
        g = QRadialGradient(cx + dx, cy + dy, radius)
        g.setColorAt(0.0, QColor(color.red(), color.green(), color.blue(),
                                int(alpha * dim * glass)))
        g.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(g)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QPointF(cx + dx, cy + dy), radius, radius)

    # 玻璃高光
    spec = QRadialGradient(cx - r * 0.34, cy - r * 0.46, r * 0.62)
    spec.setColorAt(0.0, QColor(255, 255, 255, int((30 + 16 * hover) * dim)))
    spec.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.setBrush(spec)
    painter.setPen(Qt.NoPen)
    painter.drawEllipse(QPointF(cx - r * 0.34, cy - r * 0.46), r * 0.62, r * 0.62)

    # 点击涟漪：从球心扩散一圈
    if 0.0 <= ripple <= 1.0:
        ring = r * (1.0 + 0.55 * ripple)
        alpha = int(150 * (1.0 - ripple) ** 2)
        if alpha > 0:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), alpha),
                                max(1.2, r * 0.035)))
            painter.drawEllipse(QPointF(cx, cy), ring, ring)

    painter.setClipping(False)

    # 边缘：暗描边 + 左上亮弧 + 右下极淡反光
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor(46, 53, 64), max(1.0, r * 0.03)))
    painter.drawEllipse(QPointF(cx, cy), r, r)

    bright = QColor(accent)
    bright.setAlphaF(min(1.0, (0.55 * dim + 0.35) * boost))
    pen = QPen(bright, max(1.2, r * 0.030))
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    painter.drawArc(QRectF(cx - r + 1, cy - r + 1, r * 2 - 2, r * 2 - 2), 145 * 16, 175 * 16)

    faint = QColor(accent)
    faint.setAlphaF(0.20 * dim * glass)
    pen2 = QPen(faint, max(1.0, r * 0.03))
    pen2.setCapStyle(Qt.RoundCap)
    painter.setPen(pen2)
    painter.drawArc(QRectF(cx - r + 2, cy - r + 2, r * 2 - 4, r * 2 - 4), 330 * 16, 70 * 16)

    _draw_eyes(painter, cx, cy, r, accent, dim, state, eye_open, gz, hover)


def _draw_eyes(painter: QPainter, cx: float, cy: float, r: float, accent: QColor,
               dim: float, state: str, eye_open: float, gaze: QPointF,
               hover: float) -> None:
    ex, ey = r * 0.34, -r * 0.06
    scale = 0.86 if state == "thinking" else 1.0
    open_boost = 1.0 + 0.12 * hover
    # 画布越大，眼睛按比例收一点：同比放大后显得憨
    eye_scale = 1.0 if r < 55 else 0.86
    ew = r * 0.115 * scale * eye_scale
    eh = r * 0.165 * eye_open * open_boost * eye_scale

    # 眼神偏移：鼠标在哪个方向，眼珠就往哪边挪一点
    gx = gaze.x() * r * 0.22
    gy = gaze.y() * r * 0.15

    ink = QColor(accent)
    ink.setAlphaF(min(1.0, 0.55 + 0.45 * dim))

    # 眼睛后面的柔光
    for sgn in (-1.0, 1.0):
        sx = cx + sgn * ex + gx
        sy = cy + ey + gy
        radius = max(ew, eh) * 3.6
        halo = QRadialGradient(sx, sy, radius)
        halo.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(),
                                    int((46 + 18 * hover) * dim)))
        halo.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(sx, sy), radius, radius)

    if state == "happy":
        pen = QPen(ink, max(1.6, r * 0.05))
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        for sgn in (-1, 1):
            x = cx + sgn * ex
            painter.drawArc(
                QRectF(x - ew * 1.5, cy + ey - eh * 0.5, ew * 3, eh * 1.6),
                200 * 16, 140 * 16,
            )
        return

    if state in ("sleepy", "error"):
        pen = QPen(ink, max(1.4, r * 0.045))
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        for sgn in (-1, 1):
            x = cx + sgn * ex
            painter.drawLine(QPointF(x - ew * 1.2, cy + ey), QPointF(x + ew * 1.2, cy + ey))
        return

    painter.setPen(Qt.NoPen)
    painter.setBrush(ink)
    corner = min(ew, eh)
    for sgn in (-1, 1):
        x = cx + sgn * ex + gx
        y = cy + ey + gy
        painter.drawRoundedRect(
            QRectF(x - ew, y - eh, ew * 2, eh * 2), corner, corner
        )


class OrbFace(QWidget):
    """可交互的大球：眼睛跟着鼠标转，悬停会亮，点一下会眯眼笑。

    接口和之前的 MobiusWidget / ParticleCore 保持一致
    （`set_state` / `orbSize` / `setFixedSize`），主窗口那套飞行动画不用改。
    """

    CLICK_HAPPY_SECONDS = 0.75

    def __init__(self, parent=None, size: int = 236):
        super().__init__(parent)
        self._state = "idle"
        self._size = size
        self._min_size = 20
        self.setFixedSize(size, size)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

        self._clock = 0.0
        self._eye_open = 1.0
        self._blink_countdown = random.uniform(2.5, 6.0)
        self._gaze = QPointF(0.0, 0.0)       # 当前眼神偏移（-1..1）
        self._target_gaze = QPointF(0.0, 0.0)
        self._hover = 0.0                     # 0..1 平滑过渡
        self._hover_target = 0.0
        self._ripple = -1.0                   # <0 表示没有涟漪
        self._happy_left = 0.0                # 点击后的"笑"剩余秒数
        self._base_state = "idle"

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(TICK_MS)

    # ---------- 兼容旧接口 ----------

    def get_orb_size(self) -> int:
        return self._size

    def set_orb_size(self, value: int) -> None:
        value = max(self._min_size, int(value))
        if value == self._size:
            return
        self._size = value
        self.setFixedSize(value, value)
        self.update()

    orbSize = Property(int, get_orb_size, set_orb_size)

    def set_state(self, state: str) -> None:
        self._base_state = state
        if state == self._state:
            return
        self._state = state
        self.update()

    @property
    def state(self) -> str:
        return self._state

    # ---------- 动画 ----------

    def _tick(self) -> None:
        dt = TICK_MS / 1000.0
        self._clock += dt

        # 眨眼
        self._blink_countdown -= dt
        if self._blink_countdown <= 0:
            self._eye_open = 0.12
            self._blink_countdown = random.uniform(3.0, 8.0)
        elif self._eye_open < 1.0:
            self._eye_open = min(1.0, self._eye_open + 0.16)

        # 眼神、悬停都是插值过去，鼠标一抖不会跟着抽搐
        self._gaze += (self._target_gaze - self._gaze) * min(1.0, dt * 9.0)
        self._hover += (self._hover_target - self._hover) * min(1.0, dt * 10.0)

        if self._ripple >= 0.0:
            self._ripple += dt / 0.9
            if self._ripple > 1.0:
                self._ripple = -1.0

        if self._happy_left > 0.0:
            self._happy_left -= dt
            if self._happy_left <= 0.0:
                self._state = self._base_state
        self.update()

    # ---------- 交互 ----------

    def _update_target_gaze(self, pos: QPointF) -> None:
        cx = cy = max(1.0, min(self.width(), self.height()) / 2.0)
        dx = (pos.x() - cx) / cx
        dy = (pos.y() - cy) / cy
        length = math.hypot(dx, dy)
        if length > 1.0:               # 限制在单位圆内，眼珠不会跑到球外
            dx, dy = dx / length, dy / length
        self._target_gaze = QPointF(dx, dy)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._update_target_gaze(event.position())
        super().mouseMoveEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover_target = 1.0
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover_target = 0.0
        self._target_gaze = QPointF(0.0, 0.0)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._update_target_gaze(event.position())
            self._ripple = 0.0
            self._state = "happy"
            self._happy_left = self.CLICK_HAPPY_SECONDS
            self.update()
        super().mousePressEvent(event)

    # ---------- 绘制 ----------

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        draw_orb(
            painter,
            max(12.0, float(min(self.width(), self.height()))),
            state=self._state,
            clock=self._clock,
            eye_open=self._eye_open,
            gaze=self._gaze,
            hover=self._hover,
            ripple=self._ripple,
        )

    # ---------- 省电 ----------

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        self._timer.start(TICK_MS)
        super().showEvent(event)
