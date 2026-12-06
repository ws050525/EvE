"""空态里的快捷卡片：比一行纯文字 chip 更有"可以点"的感觉。

每张卡 = 图标徽章 + 标题 + 一句说明。悬停时描边变主色、底色浮起，
按下时再压暗一档——这三个状态反馈是"可交互"最直接的信号。
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from . import theme

CARD_W = 218
CARD_H = 76


class QuickCard(QFrame):
    clicked = Signal(str)

    def __init__(self, icon: str, title: str, subtitle: str, payload: str, parent=None):
        super().__init__(parent)
        self._payload = payload
        self.setObjectName("QuickCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(theme.QUICK_CARD_QSS)
        self.setFixedSize(CARD_W, CARD_H)
        self.setCursor(Qt.PointingHandCursor)
        self.setProperty("hover", False)
        self.setProperty("pressed", False)

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(12)

        badge = QLabel(icon, self)
        badge.setAlignment(Qt.AlignCenter)
        badge.setFixedSize(34, 34)
        badge.setStyleSheet(
            f"background: rgba(94, 230, 206, 0.10); border-radius: 10px;"
            f" color: {theme.ACCENT}; font-size: 16px;"
        )
        row.addWidget(badge, 0, Qt.AlignVCenter)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        name = QLabel(title, self)
        name.setStyleSheet(
            f"color: {theme.TEXT0}; font-family: {theme.FONT_STACK}; font-size: 13px;"
            " font-weight: 600;"
        )
        note = QLabel(subtitle, self)
        note.setWordWrap(True)
        note.setStyleSheet(
            f"color: {theme.TEXT2}; font-family: {theme.FONT_STACK}; font-size: 11px;"
        )
        text.addWidget(name)
        text.addWidget(note)
        row.addLayout(text, 1)

    # ---------- 交互态 ----------

    def _state(self, name: str, on: bool) -> None:
        if self.property(name) == on:
            return
        self.setProperty(name, on)
        # 属性选择器改了要重新 polish，否则样式不刷新
        style = self.style()
        style.unpolish(self)
        style.polish(self)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._state("hover", True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._state("hover", False)
        self._state("pressed", False)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._state("pressed", True)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        pressed = bool(self.property("pressed"))
        self._state("pressed", False)
        if event.button() == Qt.LeftButton and pressed and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit(self._payload)
        super().mouseReleaseEvent(event)
