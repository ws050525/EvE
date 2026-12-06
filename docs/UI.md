# EVE 界面

重构后的实际截图（全部是窗口自身渲染，不含桌面内容）。跑 `eve_gui.py` 看到的就是这样。

## 空态

![空态](images/ui/01-hero-orb.png)

伊芙的球在首页等比放大，眼睛会跟着鼠标转，悬停会亮，点一下会眯眼笑并扩散一圈涟漪。

## 快捷卡片

| 悬停（描边变主色 + 浮起） | 每日轮换 |
| --- | --- |
| ![卡片悬停](images/ui/02-cards-hover.png) | ![快捷卡片](images/ui/03-hero-cards.png) |

两张动作卡 + 一张知识卡；动作卡点一下直接发送，知识卡点一下换下一条内容。

## 对话

![对话](images/ui/05-chat.png)

助手气泡前有一个"存在点"，用户气泡右侧对齐、不带头像。

| 悬停复制 + 等待跳动点 | 翻历史浮出回到底部 |
| --- | --- |
| ![悬停复制](images/ui/06-chat-copy-typing.png) | ![回到底部](images/ui/07-chat-scroll-bottom.png) |

## 输入区

![输入框聚焦](images/ui/04-composer-focus.png)

输入框、语音、发送收在一整块 composer 里；聚焦时整圈描边亮成主色；空输入时发送键是灰的。

## 拖放

![拖放蒙层](images/ui/08-drag-drop.png)

把文件拖进窗口时整窗提示，松手后路径自动填进输入框（含空格的路径会加引号）。

## 许可与设置

| 许可确认卡片 | API Key 对话框 | 音色选择 |
| --- | --- | --- |
| ![许可](images/ui/09-permission-card.png) | ![Key](images/ui/10-key-dialog.png) | ![音色](images/ui/11-voice-dialog.png) |

## 多任务与菜单

| 多任务条（当前任务用主色标） | 档位菜单 |
| --- | --- |
| ![任务条](images/ui/12-task-bar.png) | ![档位菜单](images/ui/13-mode-menu.png) |

## 悬浮球

| 球体 | 上方气泡 |
| --- | --- |
| ![悬浮球](images/ui/14-floating-orb.png) | ![气泡](images/ui/15-orb-bubble.png) |

和首页大球共用同一份画法（`eve_ui/orb_face.py`），只是尺寸不同。

## 重构前

![重构前](images/ui/00-before.png)
