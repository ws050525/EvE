"""空态的"核心"：一层缓慢自转的粒子壳 + 会回应你的交互。

为什么换掉莫比乌斯环：环是纯装饰，看久了没有反馈。粒子壳可以：
- 跟着鼠标改变自转方向（你动它，它就跟着偏）
- 鼠标靠近时粒子被轻轻推开，像被拨动
- 点一下从点击处扩散一圈波纹
- 不同状态换颜色和转速（思考更快、出错变红）

接口刻意和原来的 MobiusWidget 保持一致（set_state / orbSize / setFixedSize），
这样主窗口里那套"从 hero 飞到顶栏"的动画一行都不用改。
"""

from __future__ import annotations

import math
import random

from PySide6.QtCore import Property, QPointF, QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from . import theme

# 转速（rad/s）与亮度，键名沿用旧组件的状态名
STATES = {
    "boot": (0.9, 0.75),
    "idle": (0.22, 0.85),
    "listening": (0.38, 0.95),
    "thinking": (1.15, 1.00),
    "streaming": (0.55, 0.95),
    "acting": (0.70, 1.00),
    "error": (0.10, 0.80),
    "muted": (0.05, 0.30),
}

FPS = 30
PARTICLES = 132


def _fibonacci_sphere(count: int) -> list[tuple[float, float, float]]:
    """球面均匀取点：黄金角螺旋，不会像经纬度那样在两极挤成一团。"""
    points = []
    golden = math.pi * (3.0 - math.sqrt(5.0))
    for i in range(count):
        y = 1.0 - (i / max(1, count - 1)) * 2.0
        radius = math.sqrt(max(0.0, 1.0 - y * y))
        theta = golden * i
        points.append((math.cos(theta) * radius, y, math.sin(theta) * radius))
    return points


def _nearest_edges(points: list[tuple[float, float, float]], k: int = 2) -> list[tuple[int, int]]:
    """每个点连最近的 k 个邻居，去重。

    只算一次：帧内每帧重算 132² 次距离会把 CPU 吃光，
    而这些点是固定球面上的，拓扑本来就不变。
    """
    edges: set[tuple[int, int]] = set()
    for i, (x, y, z) in enumerate(points):
        best = sorted(
            ((x - ox) ** 2 + (y - oy) ** 2 + (z - oz) ** 2, j)
            for j, (ox, oy, oz) in enumerate(points) if j != i
        )[:k]
        for _, j in best:
            edges.add((min(i, j), max(i, j)))
    return sorted(edges)


class ParticleCore(QWidget):
    def __init__(self, parent=None, size: int = 236):
        super().__init__(parent)
        self._state = "idle"
        self._size = size
        self._min_size = 20
        self.setFixedSize(size, size)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

        self._points = _fibonacci_sphere(PARTICLES)
        self._edges = _nearest_edges(self._points, 2)
        self._yaw = 0.0
        self._pitch = -0.22
        self._target_yaw = 0.0
        self._target_pitch = -0.22
        self._clock = 0.0
        self._mouse = QPointF(-1e6, -1e6)   # 鼠标相对本控件的位置
        self._ripples: list[float] = []      # 每个波纹的年龄（秒）

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(int(1000 / FPS))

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
        if state not in STATES:
            state = "idle"
        if state == self._state:
            return
        self._state = state
        self.update()

    @property
    def state(self) -> str:
        return self._state

    # ---------- 动画 ----------

    def _tick(self) -> None:
        speed, _ = STATES.get(self._state, STATES["idle"])
        self._clock += 1.0 / FPS
        # 自转 + 缓慢回到鼠标诱发的目标角度
        self._yaw += speed / FPS * 0.5
        self._yaw += (self._target_yaw - self._yaw) * 0.06
        self._pitch += (self._target_pitch - self._pitch) * 0.06

        self._ripples = [age + 1.0 / FPS for age in self._ripples if age < 1.1]
        self.update()

    # ---------- 交互 ----------

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        self._mouse = pos
        cx = self.width() / 2
        cy = self.height() / 2
        # 鼠标横向位置决定偏航，纵向决定俯仰；限制幅度，别转晕
        self._target_yaw = max(-0.7, min(0.7, (pos.x() - cx) / max(1.0, cx) * 0.7))
        self._target_pitch = max(-0.6, min(0.35, -0.22 + (pos.y() - cy) / max(1.0, cy) * 0.35))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._mouse = QPointF(-1e6, -1e6)
        self._target_yaw = 0.0
        self._target_pitch = -0.22
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._ripples.append(0.0)
            self.update()
        super().mousePressEvent(event)

    # ---------- 绘制 ----------

    def paintEvent(self, event) -> None:  # noqa: N802
        size = max(12, min(self.width(), self.height()))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        _, brightness = STATES.get(self._state, STATES["idle"])
        accent = QColor(theme.DANGER) if self._state == "error" else QColor(theme.ACCENT)
        cx = cy = size / 2.0
        radius = size * 0.375

        # 中心柔光：粒子壳后面垫一层，空的地方才不"空"
        glow_radius = min(radius * 1.75, cx - 1, cy - 1)
        glow = QRadialGradient(cx, cy, glow_radius)
        alpha = int(40 * brightness)
        glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), alpha))
        glow.setColorAt(0.55, QColor(accent.red(), accent.green(), accent.blue(), alpha // 3))
        glow.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(
            int(cx - glow_radius), int(cy - glow_radius),
            int(glow_radius * 2), int(glow_radius * 2),
        )

        if size < 60:
            # 顶栏那个 26px 的小核：只画一圈点，够看清是同一个东西
            painter.setBrush(accent)
            painter.setOpacity(max(0.35, brightness))
            for i in range(10):
                angle = self._yaw * 2 + i * math.tau / 10
                px = cx + math.cos(angle) * radius * 0.8
                py = cy + math.sin(angle) * radius * 0.5
                painter.drawEllipse(QPointF(px, py), 1.4, 1.4)
            painter.setOpacity(1.0)
            return

        self._draw_edges(painter, cx, cy, radius, accent, brightness)
        self._draw_particles(painter, cx, cy, radius, accent, brightness)
        self._draw_ripples(painter, cx, cy, radius, accent)

    def _project(self, point, cx, cy, radius, scale_by_depth=True):
        x, y, z = point
        cos_y, sin_y = math.cos(self._yaw), math.sin(self._yaw)
        cos_p, sin_p = math.cos(self._pitch), math.sin(self._pitch)
        x1 = x * cos_y + z * sin_y
        z1 = -x * sin_y + z * cos_y
        y1 = y * cos_p - z1 * sin_p
        z2 = y * sin_p + z1 * cos_p
        depth = (z2 + 1.0) / 2.0
        scale = 0.82 + 0.30 * depth if scale_by_depth else 1.0
        return cx + x1 * radius * scale, cy + y1 * radius * scale, depth

    def _draw_edges(self, painter: QPainter, cx: float, cy: float, radius: float,
                    accent: QColor, brightness: float) -> None:
        for i, j in self._edges:
            x1, y1, d1 = self._project(self._points[i], cx, cy, radius)
            x2, y2, d2 = self._project(self._points[j], cx, cy, radius)
            depth = (d1 + d2) / 2.0
            if depth < 0.30:          # 背面的线不画，否则壳会糊成一团
                continue
            alpha = int((10 + 46 * depth) * brightness)
            painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), alpha), 1.0))
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    def _draw_particles(self, painter: QPainter, cx: float, cy: float, radius: float,
                        accent: QColor, brightness: float) -> None:
        cos_y, sin_y = math.cos(self._yaw), math.sin(self._yaw)
        cos_p, sin_p = math.cos(self._pitch), math.sin(self._pitch)
        mouse = self._mouse
        dot = max(1.0, radius * 0.034)

        # 按 z 排序，后画的在前面，才有前后遮挡感
        projected = []
        for x, y, z in self._points:
            # 偏航
            x1 = x * cos_y + z * sin_y
            z1 = -x * sin_y + z * cos_y
            # 俯仰
            y1 = y * cos_p - z1 * sin_p
            z2 = y * sin_p + z1 * cos_p
            projected.append((x1, y1, z2))
        projected.sort(key=lambda p: p[2])

        for x1, y1, z2 in projected:
            depth = (z2 + 1.0) / 2.0            # 0 远 → 1 近
            scale = 0.82 + 0.30 * depth
            px = cx + x1 * radius * scale
            py = cy + y1 * radius * scale

            # 鼠标排斥：靠近光标的粒子往外让一点，像被拨开
            dx = px - mouse.x()
            dy = py - mouse.y()
            dist2 = dx * dx + dy * dy
            if dist2 < (radius * 0.55) ** 2 and dist2 > 1.0:
                dist = math.sqrt(dist2)
                push = (1.0 - dist / (radius * 0.55)) * radius * 0.10
                px += dx / dist * push
                py += dy / dist * push

            alpha = int((40 + 190 * depth) * brightness)
            color = QColor(accent.red(), accent.green(), accent.blue(), alpha)
            painter.setBrush(color)
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(QPointF(px, py), dot * (0.55 + depth * 0.9),
                                dot * (0.55 + depth * 0.9))

    def _draw_ripples(self, painter: QPainter, cx: float, cy: float, radius: float,
                      accent: QColor) -> None:
        for age in self._ripples:
            progress = age / 1.1
            ring = radius * (0.30 + 0.95 * progress)
            alpha = int(150 * (1.0 - progress) ** 2)
            if alpha <= 0:
                continue
            pen = QPen(QColor(accent.red(), accent.green(), accent.blue(), alpha), 1.4)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QPointF(cx, cy), ring * 0.62, ring * 0.62)

    # ---------- 省电 ----------

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        self._timer.start(int(1000 / FPS))
        super().showEvent(event)
