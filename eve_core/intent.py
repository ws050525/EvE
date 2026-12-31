"""按用户意图判断该用哪个档位。

为什么用规则而不是让模型判断：
- 判断档位要发生在**发出消息之前**，让模型先跑一次等于把延迟翻倍；
- 档位只有三个，边界清楚，关键词规则足够准，而且完全可解释、可测；
- 判错也不致命——用户随时能用"切换到工作"这种话强制指定。

返回 None 表示"看不出来"，调用方就保持当前档位不动。
"""

from __future__ import annotations

# 桌面操作：要动用户电脑上的东西
DESKTOP_WORDS = (
    "打开", "启动", "运行", "安装", "卸载", "关闭",
    "截图", "截屏", "点击", "按下", "拖到",
    "文件夹", "目录", "文件", "路径", "桌面",
    "下载", "解压", "压缩", "重命名", "移动到", "复制到", "删除",
    "浏览器", "网页", "打开链接", "播放", "音量", "亮度",
    "exe", "快捷方式", "任务栏", "注册表",
)

# 工作模式：产出内容、要工具链
WORK_WORDS = (
    "写一篇", "写个", "写一个", "起草", "改写", "润色",
    "总结", "整理成", "归纳", "提炼", "分析一下", "对比一下",
    "报告", "方案", "计划书", "周报", "日报", "邮件", "简历",
    "文档", "表格", "ppt", "演示", "幻灯片", "大纲", "目录结构",
    "代码", "脚本", "函数", "报错", "调试", "重构",
    "翻译", "算一下", "统计", "数据",
    "待办", "清单", "安排", "梳理", "理一下", "列一下",
)

# 明显是闲聊/问答，即使撞上上面的词也别乱切
CHAT_WORDS = (
    "你好", "在吗", "你是谁", "介绍一下你自己", "好笑", "讲个笑话",
    "什么意思", "为什么", "怎么理解", "是什么",
)

# 定时 / 提醒：用户说“每天九点提醒我…”时，chat 档没有工具，得先切到有调度工具的档位
SCHEDULE_WORDS = (
    "提醒", "定时", "闹钟", "日程", "每天", "每日", "每周", "每月",
    "工作日", "每隔", "到点",
)


def _hits(text: str, words: tuple[str, ...]) -> int:
    lowered = text.lower()
    return sum(1 for word in words if word in lowered)


def classify_mode(text: str) -> str | None:
    """返回 "desktop" / "work" / "chat"，看不出来返回 None。"""
    cleaned = (text or "").strip()
    if not cleaned:
        return None

    # "什么是文件系统" 这种提问里的"文件"不是在让你动文件，先按问句处理
    if cleaned.startswith(("什么是", "啥是", "何为", "为什么叫", "了解一下")):
        return "chat"

    chat_hits = _hits(cleaned, CHAT_WORDS)
    desktop_hits = _hits(cleaned, DESKTOP_WORDS)
    work_hits = _hits(cleaned, WORK_WORDS)
    schedule_hits = _hits(cleaned, SCHEDULE_WORDS)

    # 问句式闲聊优先： "这是什么意思" 不该被当成工作
    if chat_hits and chat_hits >= max(desktop_hits, work_hits):
        return "chat"

    if desktop_hits == 0 and work_hits == 0:
        # “每天早上九点提醒我喝水”没有任何桌面 / 写作关键词，但显然要调调度工具
        if schedule_hits:
            return "work"
        # "帮我…"这种祈使句就算短，也多半是要干活，别当成闲聊
        if any(word in cleaned for word in ("帮我", "给我", "替我", "帮忙")):
            return None
        # 没有任何工具类信号：短句大概率就是聊天
        return "chat" if len(cleaned) <= 12 else None

    if desktop_hits > work_hits:
        return "desktop"
    if work_hits > desktop_hits:
        return "work"
    # 两边打平（比如"整理一下文件夹里的文档"）——桌面优先，因为它在动真实文件
    return "desktop"
