"""界面配色与通用样式。一处定义，全局引用。

v2 重构（0.29.0）：
- 底色从纯黑往冷调压，层级用"背景 < 面板 < 浮起"三级灰
- 主色保持青绿（莫比乌斯/悬浮球都吃 ACCENT_RGB），只把明度提一档
- 圆角统一：大容器 16、卡片 12、胶囊 999
"""

from __future__ import annotations

BG = "#0A0C11"
BG_TOP = "#0E121A"      # 窗口顶部的微亮，给背景一点纵深
BG_BOTTOM = "#080A0E"
PANEL = "#14171E"
BUBBLE = "#1B202A"
LINE = "#272D39"
TEXT0 = "#ECF0F5"
TEXT1 = "#99A3B4"
TEXT2 = "#5D6775"
ACCENT = "#5EE6CE"
ACCENT_RGB = (94, 230, 206)
VIOLET_RGB = (124, 140, 255)
WARN = "#F2B95C"
DANGER = "#F06A6A"

FONT_STACK = '"Microsoft YaHei UI", "Segoe UI", "Microsoft YaHei", sans-serif'

# 字号阶梯：一处定义，全局引用。hero 用 display，正文用 body，提示用 caption。
SIZE_DISPLAY = 26
SIZE_TITLE = 15
SIZE_BODY = 14
SIZE_LABEL = 13
SIZE_SMALL = 12
SIZE_CAPTION = 11


def label_qss(size: int = SIZE_LABEL, color: str = TEXT1, weight: int = 400) -> str:
    """QLabel 的统一文字样式。

    界面里之前到处是 `font-size: 13px` 这种手写串，改一次字号要翻十几个地方。
    统一从这里取，层级才是"统一"的。
    """
    return (
        f"color: {color}; font-family: {FONT_STACK};"
        f" font-size: {size}px; font-weight: {weight};"
    )

# 统一的输入框：合成式输入区也复用它
INPUT_QSS = f"""
QLineEdit {{
    background: {PANEL};
    border: 1px solid {LINE};
    border-radius: 12px;
    padding: 11px 14px;
    color: {TEXT0};
    font-family: {FONT_STACK};
    font-size: 14px;
    selection-background-color: {ACCENT};
    selection-color: {BG};
}}
QLineEdit:focus {{
    border: 1px solid {ACCENT};
}}
QLineEdit:disabled {{
    color: {TEXT2};
}}
"""

FLAT_BUTTON_QSS = f"""
QPushButton {{
    background: transparent;
    border: none;
    color: {TEXT1};
    font-family: {FONT_STACK};
    font-size: 13px;
    padding: 6px 10px;
    border-radius: 8px;
}}
QPushButton:hover {{
    background: {BUBBLE};
    color: {TEXT0};
}}
QPushButton:disabled {{
    color: {TEXT2};
}}
"""

SEND_BUTTON_QSS = f"""
QPushButton {{
    background: {ACCENT};
    border: none;
    border-radius: 12px;
    color: #06211C;
    font-family: {FONT_STACK};
    font-size: 13px;
    font-weight: 600;
    padding: 10px 18px;
}}
QPushButton:hover {{
    background: #79F0DB;
}}
QPushButton:pressed {{
    background: #4EC9B3;
}}
QPushButton:disabled {{
    background: #1C2529;
    color: {TEXT2};
}}
"""

CHIP_QSS = f"""
QPushButton {{
    background: {PANEL};
    border: 1px solid {LINE};
    border-radius: 999px;
    color: {TEXT1};
    font-family: {FONT_STACK};
    font-size: 12px;
    padding: 9px 18px;
}}
QPushButton:hover {{
    border-color: {ACCENT};
    color: {TEXT0};
}}
QPushButton:pressed {{
    background: {BUBBLE};
}}
"""

MODE_CHIP_QSS = f"""QPushButton {{
    color: {TEXT1};
    background: {PANEL};
    border: 1px solid {LINE};
    border-radius: 999px;
    padding: 0 12px;
    font-family: {FONT_STACK};
    font-size: 11px;
}}
QPushButton:hover {{
    color: {TEXT0};
    border-color: #3A4350;
}}
QPushButton::menu-indicator {{ width: 0; }}
"""

# 权限开关：平时低调，打开"完全权限"时整颗变成警示色——它在关掉所有确认，
# 用户随时应该能一眼看见自己当前处在哪个状态。
PERM_CHIP_QSS = f"""QPushButton {{
    color: {TEXT2};
    background: {PANEL};
    border: 1px solid {LINE};
    border-radius: 999px;
    padding: 0 12px;
    font-family: {FONT_STACK};
    font-size: 11px;
}}
QPushButton:hover {{ color: {TEXT0}; border-color: #3A4350; }}
"""

PERM_CHIP_ON_QSS = f"""QPushButton {{
    color: {WARN};
    background: rgba(242, 185, 92, 0.10);
    border: 1px solid rgba(242, 185, 92, 0.55);
    border-radius: 999px;
    padding: 0 12px;
    font-family: {FONT_STACK};
    font-size: 11px;
}}
QPushButton:hover {{ color: {WARN}; border-color: {WARN}; }}
"""

# 多任务条：当前任务用主色标记（琥珀只留给"完全权限"这种警示状态）
TASK_CHIP_QSS = f"""QPushButton {{
    color: {TEXT1};
    background: transparent;
    border: 1px solid {LINE};
    border-radius: 999px;
    padding: 0 12px;
    font-family: {FONT_STACK};
    font-size: 11px;
}}
QPushButton:hover {{ color: {TEXT0}; border-color: #3A4350; }}
"""

TASK_CHIP_ACTIVE_QSS = f"""QPushButton {{
    color: {ACCENT};
    background: rgba(94, 230, 206, 0.10);
    border: 1px solid rgba(94, 230, 206, 0.55);
    border-radius: 999px;
    padding: 0 12px;
    font-family: {FONT_STACK};
    font-size: 11px;
}}
QPushButton:hover {{ color: {ACCENT}; border-color: {ACCENT}; }}
"""

# 许可交互的两个按钮：允许（实心强调）与拒绝（描边低调）。
# 悬浮球气泡和主窗口卡片共用这一套，避免两处长得不一样。
ALLOW_BUTTON_QSS = f"""
QPushButton {{
    background: {ACCENT};
    border: none;
    border-radius: 8px;
    color: #06211C;
    font-family: {FONT_STACK};
    font-size: 11px;
    font-weight: 600;
    padding: 5px 14px;
}}
QPushButton:hover {{ background: #79F0DB; }}
"""

DENY_BUTTON_QSS = f"""
QPushButton {{
    background: transparent;
    border: 1px solid {LINE};
    border-radius: 8px;
    color: {TEXT1};
    font-family: {FONT_STACK};
    font-size: 11px;
    padding: 5px 12px;
}}
QPushButton:hover {{
    color: {TEXT0};
    border-color: #3A4350;
    background: {PANEL};
}}
"""

# 主窗口里的许可卡片
CONFIRM_CARD_QSS = f"""
QFrame#ConfirmCard {{
    background: {BUBBLE};
    border: 1px solid #333B48;
    border-radius: 14px;
}}
"""
# 输入区：整块合成式容器。里面输入框不再画自己的边框，
# 这样"输入 + 语音 + 发送"读起来是一个控件，而不是四个并排的方块。
COMPOSER_QSS = f"""
QFrame#composer {{
    background: {PANEL};
    border: 1px solid {LINE};
    border-radius: 18px;
}}
QFrame#composer QLineEdit {{
    background: transparent;
    border: none;
    padding: 4px 8px;
    color: {TEXT0};
    font-family: {FONT_STACK};
    font-size: 14px;
    selection-background-color: {ACCENT};
    selection-color: {BG};
}}
QFrame#composer QLineEdit:disabled {{
    color: {TEXT2};
}}
"""

# 聚焦版：只比常态多一行描边颜色
COMPOSER_QSS_FOCUSED = COMPOSER_QSS.replace(
    f"border: 1px solid {LINE};", f"border: 1px solid {ACCENT};", 1
)

# 空态的快捷卡片：正常 / 悬停（主色描边 + 浮起）/ 按下（压暗）三态
QUICK_CARD_QSS = f"""
QFrame#QuickCard {{
    background: {PANEL};
    border: 1px solid {LINE};
    border-radius: 14px;
}}
QFrame#QuickCard[hover="true"] {{
    background: {BUBBLE};
    border: 1px solid {ACCENT};
}}
QFrame#QuickCard[hover="true"][pressed="true"] {{
    background: #232A36;
    border: 1px solid {ACCENT};
}}
"""

# composer 里的次要按钮（语音 / 继续）：平时是幽灵按钮，悬浮才浮出来
GHOST_BUTTON_QSS = f"""
QPushButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 12px;
    color: {TEXT1};
    font-family: {FONT_STACK};
    font-size: 12px;
    padding: 0 12px;
}}
QPushButton:hover {{
    background: {BUBBLE};
    border-color: {LINE};
    color: {TEXT0};
}}
QPushButton:disabled {{
    color: {TEXT2};
}}
"""

# API Key 设置对话框
DIALOG_QSS = f"""
QDialog {{
    background: {PANEL};
    color: {TEXT0};
    font-family: {FONT_STACK};
}}
QLabel {{ color: {TEXT1}; font-size: 11px; }}
QComboBox {{
    background: {BUBBLE};
    border: 1px solid {LINE};
    border-radius: 8px;
    color: {TEXT0};
    padding: 6px 10px;
    font-family: {FONT_STACK};
    font-size: 12px;
}}
QComboBox::drop-down {{
    border: none;
    background: transparent;
    width: 22px;
}}
QComboBox::down-arrow {{
    image: none;
    width: 0;
    height: 0;
}}
QComboBox QAbstractItemView {{
    background: {PANEL};
    border: 1px solid {LINE};
    color: {TEXT0};
    selection-background-color: {BUBBLE};
}}
QPushButton {{
    background: transparent;
    border: 1px solid {LINE};
    border-radius: 9px;
    color: {TEXT1};
    font-family: {FONT_STACK};
    font-size: 12px;
    padding: 7px 16px;
}}
QPushButton:hover {{ color: {TEXT0}; border-color: #3A4350; background: {BUBBLE}; }}
"""

MENU_QSS = f"""
QMenu {{
    background: {PANEL};
    border: 1px solid {LINE};
    border-radius: 12px;
    padding: 6px;
    color: {TEXT0};
    font-family: {FONT_STACK};
    font-size: 12px;
}}
QMenu::item {{
    padding: 7px 22px 7px 14px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background: {BUBBLE};
}}
"""

BROWSER_QSS = f"""QTextBrowser {{    background: transparent;
    border: none;
    color: {TEXT0};
    font-family: {FONT_STACK};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 4px;
}}
QScrollBar::handle:vertical {{
    background: #2A313B;
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: #3A4350;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
"""


# 气泡悬停：描边提亮一档，暗示"这条可以交互"（选中/复制）
BUBBLE_HOVER_QSS_SUFFIX = "; border-color: #38424E;"
