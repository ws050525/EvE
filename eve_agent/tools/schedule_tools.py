"""定时任务工具：让伊芙自己记住「每天几点提醒 / 每周几做什么」。

工具只负责增删查和开关；真正到点触发、执行与通知在界面层。
- reminder：到点只发一条提醒，不调用模型；
- task：到点开一个 Agent 任务去实际执行，仍受档位工具权限约束。
"""

from __future__ import annotations

from typing import Any

from eve_core.scheduler import SchedulerError, ScheduleStore

from .registry import ToolRegistry, ToolSpec

_STATUS_CN = {
    "running": "执行中",
    "done": "已完成",
    "error": "出错",
    "notified": "已提醒",
    "missed": "错过跳过",
    "cancelled": "已停止",
    "interrupted": "中途停下",
}


def _store(cfg) -> ScheduleStore:
    return ScheduleStore(getattr(cfg, "data_dir", None) if cfg else None)


def _add(args: dict[str, Any], cfg, store: ScheduleStore) -> str:
    kind = str(args.get("kind") or "").strip().lower()
    mode = str(args.get("mode") or "work").strip() or "work"
    if kind in {"task", "任务", "执行"}:
        modes = getattr(cfg, "modes", {}) if cfg else {}
        if modes and mode not in modes:
            available = " / ".join(sorted(modes))
            return f"[error] 没有「{mode}」档位；可选：{available}"
    try:
        item = store.add(
            title=str(args.get("title") or ""),
            prompt=str(args.get("prompt") or ""),
            kind=kind,
            repeat=str(args.get("repeat") or ""),
            time=str(args.get("time") or ""),
            weekday=args.get("weekday"),
            date=str(args.get("date") or ""),
            mode=mode,
        )
    except SchedulerError as exc:
        return f"[error] {exc}"
    kind_text = "提醒" if item.kind == "reminder" else f"任务（{item.mode} 档）"
    return (
        f"[ok] 已添加{kind_text} {item.id}「{item.title}」："
        f"{item.when_text()}，下次 {item.next_text()}"
    )


def _list(cfg, store: ScheduleStore) -> str:
    items = store.list()
    if not items:
        return "[ok] 还没有定时任务或提醒。"
    lines = [f"共 {len(items)} 条："]
    for item in items:
        state = "" if item.enabled else "（已停用）"
        kind_text = "提醒" if item.kind == "reminder" else f"任务/{item.mode}"
        status = _STATUS_CN.get(item.last_status, item.last_status)
        last = f"；上次 {item.last_run[:16]} {status}".rstrip() if item.last_run else ""
        if item.last_result:
            last += f"：{item.last_result[:60]}"
        lines.append(
            f"- {item.id}「{item.title}」{item.when_text()} · {kind_text}"
            f" · 下次 {item.next_text()}{state}{last}"
        )
    return "\n".join(lines)


def _remove(args: dict[str, Any], store: ScheduleStore) -> str:
    sid = str(args.get("id") or "").strip()
    if not sid:
        return "[error] 缺少 id；先用 schedule_list 看编号"
    if not store.remove(sid):
        return f"[error] 没有编号 {sid} 的定时任务"
    return f"[ok] 已删除定时任务 {sid}"


def _toggle(args: dict[str, Any], store: ScheduleStore) -> str:
    sid = str(args.get("id") or "").strip()
    if not sid:
        return "[error] 缺少 id；先用 schedule_list 看编号"
    enabled = bool(args.get("enabled", True))
    item = store.set_enabled(sid, enabled)
    if item is None:
        return f"[error] 没有编号 {sid} 的定时任务"
    if not item.enabled:
        return f"[ok] {sid}「{item.title}」已停用，或者已经没有将来的触发时间"
    return f"[ok] {sid}「{item.title}」已启用，下次 {item.next_text()}"


def register_schedules(registry: ToolRegistry, cfg=None) -> None:
    store = _store(cfg)

    registry.register(
        ToolSpec(
            name="schedule_add",
            description=(
                "添加定时提醒或定时任务。用户说「每天/每周/工作日/明天几点提醒我」或"
                "「每天几点帮我做某事」时用这个记住。\n"
                "- kind=reminder：到点只发通知，正文是提醒内容；\n"
                "- kind=task：到点让伊芙实际去做，prompt 写完整请求（如「整理今天三条科技新闻」），"
                "会消耗模型额度，执行时工具权限照常生效。\n"
                "time 用 24 小时制 HH:MM；repeat=once 要 date（YYYY-MM-DD，且必须在将来）；"
                "repeat=weekly 要 weekday（1=周一 … 7=周日）；repeat=weekdays 是周一到周五。\n"
                "绝对时间由你按当前日期换算好再填，不要把「明天」「下周五」原样写进 date。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "短标题，例如「喝水」「科技新闻」"},
                    "prompt": {
                        "type": "string",
                        "description": "提醒正文，或交给伊芙执行的完整请求",
                    },
                    "kind": {
                        "type": "string",
                        "enum": ["reminder", "task"],
                        "description": "reminder=只提醒；task=到点实际执行",
                    },
                    "repeat": {
                        "type": "string",
                        "enum": ["once", "daily", "weekly", "weekdays"],
                        "description": "一次 / 每天 / 每周 / 工作日",
                    },
                    "time": {"type": "string", "description": "本地时间 HH:MM，例如 09:00"},
                    "date": {
                        "type": "string",
                        "description": "repeat=once 时必填，YYYY-MM-DD，必须在将来",
                    },
                    "weekday": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 7,
                        "description": "repeat=weekly 时必填，1=周一 … 7=周日",
                    },
                    "mode": {
                        "type": "string",
                        "description": "task 用哪个档位：work（默认，查资料/写东西/看网页）或 desktop（操作本机界面）",
                    },
                },
                "required": ["title", "prompt", "kind", "repeat", "time"],
            },
            handler=lambda args: _add(args, cfg, store),
            risk="low",
        )
    )
    registry.register(
        ToolSpec(
            name="schedule_list",
            description="列出所有定时任务和提醒（编号、时间、下次触发、启停、上次结果）。用户问「我有哪些定时任务」时用。",
            parameters={"type": "object", "properties": {}},
            handler=lambda args: _list(cfg, store),
            risk="low",
        )
    )
    registry.register(
        ToolSpec(
            name="schedule_remove",
            description="删除一条定时任务或提醒。不确定编号就先 schedule_list。",
            parameters={
                "type": "object",
                "properties": {"id": {"type": "string", "description": "编号，如 sch-0001"}},
                "required": ["id"],
            },
            handler=lambda args: _remove(args, store),
            risk="low",
        )
    )
    registry.register(
        ToolSpec(
            name="schedule_toggle",
            description="启用或停用一条定时任务，不删除。停用后到点不会运行。",
            parameters={
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "编号，如 sch-0001"},
                    "enabled": {"type": "boolean", "description": "true=启用，false=停用"},
                },
                "required": ["id", "enabled"],
            },
            handler=lambda args: _toggle(args, store),
            risk="low",
        )
    )
