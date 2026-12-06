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

# 动作池：点一下就把这句话发出去
ACTION_POOL = (
    ("✎", "打开记事本", "把笔记工具拉起来", "打开记事本"),
    ("✦", "解释 Agent", "一句话讲清它能干什么", "解释一下什么是 Agent"),
    ("☰", "整理待办", "把今天要做的事理成清单", "帮我理一下今天的待办"),
    ("◎", "查一个概念", "让我先搜再回答", "帮我查一下最近有什么值得关注的科技新闻"),
    ("✉", "写一封邮件", "说清事由，我来起草", "帮我写一封邮件，说明这周进度"),
    ("◈", "分拣文件", "按类型把下载目录理一遍", "帮我把下载文件夹里的文件按类型分好"),
    ("▤", "做一份报告", "先出大纲再填内容", "帮我写一份本周工作汇报的大纲"),
    ("▣", "看看屏幕", "我先截个图再分析", "看一下我现在屏幕上的内容"),
)

# 知识卡：告诉你"我能干什么、边界在哪"，点一下换一张
TIP_POOL = (
    ("◍", "我能读文件", "但改文件前一定会先问你"),
    ("◍", "说「切换到工作」", "就能立刻换档，不用点菜单"),
    ("◍", "拖个文件进窗口", "路径会自动填进输入框"),
    ("◍", "双击气泡能选中", "悬停还会浮出复制按钮"),
    ("◍", "语音说空格键", "输入框空着时按空格开始说话"),
    ("◍", "长任务可以叫停", "发送键会变成「停止」"),
    ("◍", "按 Ctrl+T 开新任务", "旧任务会在后台继续跑"),
)


def daily_pick(pool, count: int, salt: str = ""):
    """按日期做种子挑几条：同一天打开看到的是同一组，第二天会换。"""
    import datetime
    import random

    seed = int(datetime.date.today().strftime("%Y%m%d")) + sum(map(ord, salt))
    rng = random.Random(seed)
    items = list(pool)
    rng.shuffle(items)
    return items[:count]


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

        self._icon = badge = QLabel(icon, self)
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
        self._name = name = QLabel(title, self)
        name.setStyleSheet(
            f"color: {theme.TEXT0}; font-family: {theme.FONT_STACK}; font-size: 13px;"
            " font-weight: 600;"
        )
        self._note = note = QLabel(subtitle, self)
        note.setWordWrap(True)
        note.setStyleSheet(
            f"color: {theme.TEXT2}; font-family: {theme.FONT_STACK}; font-size: 11px;"
        )
        text.addWidget(name)
        text.addWidget(note)
        row.addLayout(text, 1)

    def set_content(self, icon: str, title: str, subtitle: str, payload: str = "") -> None:
        """换掉卡片上的字。知识卡点一下就靠它轮换到下一条。"""
        self._payload = payload
        self._icon.setText(icon)
        self._name.setText(title)
        self._note.setText(subtitle)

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
