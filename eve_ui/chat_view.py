"""聊天视图：头像 + 气泡 + 时间戳，支持流式追加。

为什么不用 QTextBrowser：左右对齐的气泡、头像、进入动画，用富文本文档做都要靠表格硬凑，
而且流式追加时要处理游标位置。拆成一行一个控件之后，这些都变成普通的布局问题。
"""

from __future__ import annotations

import math
from datetime import datetime

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import theme

AVATAR = 26
MAX_BUBBLE = 520
STAMP_GAP = 180  # 两次消息间隔超过这个秒数，就插一条时间戳


class Avatar(QWidget):
    """小徽标：画成和空态莫比乌斯同源的"咬合双弧"，一眼能认出是同一个身份。

    用户气泡不加头像——右侧对齐本身已经说明了是谁说的，多一个圆圈反而吵。
    """

    def __init__(self, role: str, size: int = AVATAR, parent=None):
        super().__init__(parent)
        self._role = role
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = self.rect().adjusted(0, 0, -1, -1)
        accent = QColor(theme.DANGER) if self._role == "system" else QColor(theme.ACCENT)

        # 一枚"存在点"：外圈柔和光晕 + 中心实心点。
        # 之前画双弧会读成"C"或加载圈，小尺寸下反而有歧义。
        size = min(rect.width(), rect.height())
        center = rect.center()
        glow = QRadialGradient(center, size * 0.5)
        glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 90))
        glow.setColorAt(0.55, QColor(accent.red(), accent.green(), accent.blue(), 26))
        glow.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(rect)

        core = QColor(accent)
        core.setAlpha(235)
        painter.setBrush(core)
        radius = size * 0.20
        painter.drawEllipse(center, radius, radius)


class MessageRow(QWidget):
    def __init__(self, role: str, text: str = "", parent=None):
        super().__init__(parent)
        self.role = role
        self.avatar = Avatar(role, AVATAR, self) if role != "user" else None

        self.bubble = QLabel(text, self)
        self.bubble.setWordWrap(True)
        self.bubble.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse
        )
        self.bubble.setOpenExternalLinks(True)  # 点链接直接用系统浏览器打开
        self.bubble.setMaximumWidth(MAX_BUBBLE)
        self._base_qss = self._bubble_qss(role)
        self.bubble.setStyleSheet(self._base_qss)
        self._hover_qss = (
            self._base_qss.rstrip().rstrip(";")
            + theme.BUBBLE_HOVER_QSS_SUFFIX
        )

        self._text = text
        self.copy_btn = QPushButton("复制", self)
        self.copy_btn.setCursor(Qt.PointingHandCursor)
        self.copy_btn.setFixedHeight(22)
        self.copy_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; border: 1px solid {theme.LINE};"
            f" border-radius: 7px; color: {theme.TEXT2};"
            f" font-family: {theme.FONT_STACK}; font-size: 10px; padding: 0 8px; }}"
            f" QPushButton:hover {{ color: {theme.TEXT0}; border-color: #3A4350; }}"
        )
        self.copy_btn.setVisible(False)
        self.copy_btn.clicked.connect(self._copy)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(9)
        if role == "user":
            row.addStretch(1)
            row.addWidget(self.copy_btn, 0, Qt.AlignTop)
            row.addWidget(self.bubble, 0, Qt.AlignTop)
        else:
            row.addWidget(self.avatar, 0, Qt.AlignTop)
            row.addSpacing(2)
            row.addWidget(self.bubble, 0, Qt.AlignTop)
            row.addWidget(self.copy_btn, 0, Qt.AlignTop)
            row.addStretch(1)

        if text:
            self.set_text(text)

    @staticmethod
    def _bubble_qss(role: str) -> str:
        if role == "user":
            background, color, bl, br = "#12332B", theme.TEXT0, 4, 14
        elif role == "system":
            background, color, bl, br = "#2A1D1D", theme.DANGER, 14, 14
        else:
            background, color, bl, br = theme.BUBBLE, theme.TEXT0, 14, 4
        return (
            f"background: {background};"
            f" border: 1px solid {theme.LINE};"
            f" border-top-left-radius: 14px; border-top-right-radius: 14px;"
            f" border-bottom-left-radius: {bl}px; border-bottom-right-radius: {br}px;"
            f" padding: 11px 15px; color: {color};"
            f" font-family: {theme.FONT_STACK}; font-size: 14px;"
        )

    def enterEvent(self, event) -> None:  # noqa: N802
        if self.role != "system":
            self.bubble.setStyleSheet(self._hover_qss)
            if self._text.strip():
                self.copy_btn.setVisible(True)
                self.copy_btn.raise_()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.bubble.setStyleSheet(self._base_qss)
        self.copy_btn.setVisible(False)
        super().leaveEvent(event)

    def _fit_width(self, text: str) -> None:
        """短消息不要折行。

        QLabel 算 sizeHint 时不带 QSS 的 padding，气泡拿到 106px 宽、
        减去左右 padding 30px 只剩 76px，6 个汉字就被折成两行。
        这里按"最长一行"的实际像素宽直接把最小宽度钉住。
        """
        if not text:
            self.bubble.setMinimumWidth(0)
            return
        # 必须先 polish：否则量到的是默认 9pt 字体，而气泡实际按 QSS 的 14px 渲染，
        # 量出来的宽度会偏小，短句照样折行
        self.bubble.ensurePolished()
        metrics = self.bubble.fontMetrics()
        longest = max(text.split(chr(10)), key=len)
        need = metrics.horizontalAdvance(longest) + 36  # padding 30 + 描边 2 + 余量
        if need <= MAX_BUBBLE:
            # 一行放得下：直接关掉自动折行，短句绝不会被拆成两行
            self.bubble.setWordWrap(False)
            self.bubble.setMinimumWidth(need)
        else:
            self.bubble.setWordWrap(True)
            self.bubble.setMinimumWidth(0)

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self._text)
        self.copy_btn.setText("已复制")
        QTimer.singleShot(1100, lambda: self.copy_btn.setText("复制"))

    def set_text(self, text: str) -> None:
        self._text = text
        # 带 markdown 结构（表格/加粗/标题/列表）时渲染成富文本，
        # 否则纯文本模式下表格会被 QLabel 折成乱序的一团。
        from .markdown import has_table, looks_like_markdown, render_markdown

        if looks_like_markdown(text):
            if has_table(text):
                self.bubble.setWordWrap(True)
                self.bubble.setMinimumWidth(0)
                self.bubble.setFixedWidth(MAX_BUBBLE)
            else:
                self._fit_width(text)
            self.bubble.setTextFormat(Qt.RichText)
            self.bubble.setText(render_markdown(text))
            self.bubble.ensurePolished()
            self.bubble.updateGeometry()
            return

        self._fit_width(text)
        # 文本照原样显示；带网址时才转成富文本，让链接可点
        from .links import has_url, linkify

        if has_url(text):
            self.bubble.setTextFormat(Qt.RichText)
            self.bubble.setText(linkify(text))
        else:
            self.bubble.setTextFormat(Qt.PlainText)
            self.bubble.setText(text)
        # 让气泡按内容宽度伸展，但只增不减，避免流式时来回抖
        # 必须先 polish：否则量到的是默认 9pt 字体，而气泡实际按 QSS 的 14px 渲染，
        # 量出来的宽度会偏小，短句照样折行
        self.bubble.ensurePolished()
        metrics = self.bubble.fontMetrics()
        longest = max(
            (metrics.horizontalAdvance(line) for line in text.split("\n")), default=0
        )
        target = min(MAX_BUBBLE, max(96, longest + 34))
        if target > self.bubble.width():
            self.bubble.setFixedWidth(target)
        self.bubble.updateGeometry()


def _args_preview(name: str, args: dict, limit: int = 110) -> str:
    """工具参数的一行摘要。

    有的工具参数里塞的是整篇文章（office_write 的 sections），原样渲染会撑出一大块，
    所以按工具类型挑重点：计划只看几步，写文件只看路径。
    """
    if not args:
        return "无参数"

    if name == "todo_write":
        items = args.get("items")
        if isinstance(items, list):
            current = ""
            for item in items:
                if isinstance(item, dict) and item.get("status") == "in_progress":
                    current = str(item.get("content") or "")
            tail = f" · {current}" if current else ""
            return f"{len(items)} 步{tail}"

    bits: list[str] = []
    for key, value in args.items():
        text = str(value).replace("\n", " ")
        if len(text) > 36:
            text = text[:36] + "…"
        bits.append(f"{key}={text}")
    line = "，".join(bits)
    return line if len(line) <= limit else line[:limit] + "…"


class ToolRow(QWidget):
    """工具调用的单行提示：居中小胶囊，执行完原地改状态。

    不换行：参数摘要太长就截断。换行会把一行提示撑成三行，反而更难扫。
    """

    def __init__(self, name: str, args: dict, parent=None):
        super().__init__(parent)
        preview = _args_preview(name, args, limit=64)
        self.name = name
        self.label = QLabel(f"⚙ {name}（{preview}）", self)
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setWordWrap(False)
        self.label.setMaximumWidth(MAX_BUBBLE)
        self.label.setStyleSheet(self._qss(theme.TEXT1))
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(self.label)
        row.addStretch(1)

    @staticmethod
    def _qss(color: str) -> str:
        return (
            f"color: {color}; background: {theme.PANEL};"
            f" border: 1px solid {theme.LINE}; border-radius: 999px;"
            f" padding: 6px 14px; font-family: {theme.FONT_STACK}; font-size: 11px;"
        )

    def set_result(self, ok: bool, detail: str = "") -> None:
        mark = "✓" if ok else "✕"
        color = theme.TEXT2 if ok else theme.DANGER
        text = f"{mark} {self.name}"
        if detail:
            # 工具返回值自带 [ok]/[error] 前缀，和前面的 ✓ 重复了
            clean = detail.strip()
            for prefix in ("[ok]", "[error]", "[denied]"):
                if clean.startswith(prefix):
                    clean = clean[len(prefix):].strip()
                    break
            clean = clean.replace("\n", " ")
            short = clean if len(clean) <= 46 else clean[:46] + "…"
            if short:
                text += f" · {short}"
        self.label.setText(text)
        self.label.setStyleSheet(self._qss(color))


class TypingRow(QWidget):
    """等待回复时的三个跳动点。

    空白等待最让人怀疑"是不是卡了"；三个点在动，至少说明还活着。
    纯 paintEvent 画，不额外起控件，开销可以忽略。
    """

    DOTS = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self._phase = 0.0
        dot = 7
        gap = 6
        self.setFixedSize(AVATAR + 2 + dot * self.DOTS + gap * (self.DOTS - 1) + 20, AVATAR)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(90)

    def _tick(self) -> None:
        self._phase += 0.22
        self.update()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        dot = 7
        gap = 6
        x = AVATAR + 10
        y = AVATAR / 2
        for i in range(self.DOTS):
            # 每个点错开 1/3 个周期，看起来像从左往右荡过去
            wave = math.sin(self._phase - i * 1.1)
            alpha = int(90 + 120 * max(0.0, wave))
            color = QColor(theme.ACCENT_RGB[0], theme.ACCENT_RGB[1], theme.ACCENT_RGB[2], alpha)
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(int(x + i * (dot + gap)), int(y - dot / 2), dot, dot)


class ChatView(QScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # 滚动区默认会画一层 palette Base 底色，在半透明窗口里就是一块浅灰。
        # 用对象名精确指定，避免样式级联到气泡。
        self.setObjectName("chatView")
        self.setStyleSheet(
            theme.BROWSER_QSS + " QScrollArea#chatView { background: transparent; border: none; }"
        )
        self.viewport().setObjectName("chatViewport")
        self.viewport().setStyleSheet("#chatViewport { background: transparent; }")
        self.viewport().setAutoFillBackground(False)

        self._container = QWidget(self)
        self._container.setObjectName("chatContainer")
        self._container.setStyleSheet("#chatContainer { background: transparent; }")
        self._container.setAutoFillBackground(False)
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(0, 6, 0, 6)
        self._layout.setSpacing(14)
        self._layout.addStretch(1)
        self.setWidget(self._container)

        self._last_time: datetime | None = None
        self._stream_row: MessageRow | None = None
        self._stream_buffer = ""
        self._typing: TypingRow | None = None

        # 往回翻历史时右下角浮出"回到底部"
        self._to_bottom = QPushButton("↓", self.viewport())
        self._to_bottom.setCursor(Qt.PointingHandCursor)
        self._to_bottom.setFixedSize(34, 34)
        self._to_bottom.setStyleSheet(
            f"QPushButton {{ background: {theme.PANEL}; border: 1px solid {theme.LINE};"
            f" border-radius: 17px; color: {theme.TEXT1}; font-size: 15px; }}"
            f" QPushButton:hover {{ color: {theme.TEXT0}; border-color: {theme.ACCENT}; }}"
        )
        self._to_bottom.setToolTip("回到底部")
        self._to_bottom.clicked.connect(self._do_scroll)
        self._to_bottom.hide()
        self.verticalScrollBar().valueChanged.connect(self._update_to_bottom)

    # ---------- 布局辅助 ----------

    def _insert(self, widget: QWidget) -> None:
        self._layout.insertWidget(self._layout.count() - 1, widget)

    def _stamp(self) -> None:
        now = datetime.now()
        if self._last_time and (now - self._last_time).total_seconds() < STAMP_GAP:
            return
        label = QLabel(now.strftime("%H:%M"), self._container)
        label.setAlignment(Qt.AlignCenter)
        label.setStyleSheet(
            f"color: {theme.TEXT2}; font-family: {theme.FONT_STACK}; font-size: 11px;"
            " padding: 6px 0 2px 0;"
        )
        self._insert(label)
        self._last_time = now

    def _fade_in(self, widget: QWidget) -> None:
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", widget)
        anim.setDuration(180)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.finished.connect(lambda: widget.setGraphicsEffect(None))
        anim.start(QPropertyAnimation.DeleteWhenStopped)

    def _update_to_bottom(self) -> None:
        bar = self.verticalScrollBar()
        # 差 40px 以内都算"已经在底部"，否则按钮会一直闪
        self._to_bottom.setVisible(bar.value() < bar.maximum() - 40)
        if self._to_bottom.isVisible():
            self._to_bottom.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._to_bottom.move(self.width() - 34 - 18, self.height() - 34 - 16)

    def _scroll_bottom(self) -> None:
        QTimer.singleShot(0, self._do_scroll)

    def _do_scroll(self) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())

    # ---------- 打字指示器 ----------

    def show_typing(self) -> None:
        if self._typing is not None:
            return
        self._typing = TypingRow(self._container)
        self._insert(self._typing)
        self._scroll_bottom()

    def hide_typing(self) -> None:
        if self._typing is None:
            return
        self._typing.setParent(None)
        self._typing.deleteLater()
        self._typing = None

    # ---------- 对外 ----------

    def add_message(self, role: str, text: str) -> None:
        if role != "user":
            self.hide_typing()
        self._stamp()
        row = MessageRow(role, text, self._container)
        self._insert(row)
        self._fade_in(row)
        self._scroll_bottom()

    def add_tool(self, name: str, args: dict) -> ToolRow:
        row = ToolRow(name, args, self._container)
        self._insert(row)
        self._fade_in(row)
        self._scroll_bottom()
        return row

    def add_note(self, text: str) -> None:
        """居中的一行说明，用于档位切换之类的系统提示。"""
        label = QLabel(text, self._container)
        label.setAlignment(Qt.AlignCenter)
        label.setStyleSheet(
            f"color: {theme.TEXT2}; font-family: {theme.FONT_STACK};"
            " font-size: 11px; padding: 4px 0;"
        )
        self._insert(label)
        self._scroll_bottom()

    def begin_stream(self) -> None:
        self.hide_typing()
        self._stamp()
        self._stream_buffer = ""
        self._stream_row = MessageRow("assistant", "", self._container)
        self._insert(self._stream_row)
        self._fade_in(self._stream_row)
        self._scroll_bottom()

    def push_chunk(self, delta: str) -> None:
        if self._stream_row is None:
            self.begin_stream()
        self._stream_buffer += delta
        self._stream_row.set_text(self._stream_buffer)
        self._scroll_bottom()

    def end_stream(self, final: str) -> None:
        if self._stream_row is not None:
            self._stream_row.set_text(final)
            self._stream_row = None
            self._stream_buffer = ""
            self._scroll_bottom()

    def clear(self) -> None:
        while self._layout.count() > 1:
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._last_time = None
        self._stream_row = None
        self._stream_buffer = ""
        self._typing = None
