"""定时任务与提醒：数据、时间计算、状态推进。

这一层不依赖 Qt，也不调用模型——只回答三件事：

1. 一条计划下一次什么时候该跑；
2. 到点了吗（错过太久的算过期，不补跑）；
3. 跑完 / 失败后状态怎么记。

真正投递给 Agent 或托盘通知由界面层负责。`.data/schedules.json` 是唯一数据源，
每次操作都从磁盘读、原子写回，保证多个 Agent 线程和界面看到的是同一份计划。

支持四种重复方式：一次（once）、每天（daily）、每周（weekly）、工作日（weekdays）。
时间均为本机本地时间。电脑睡眠 / 关机期间不会执行；恢复后只补跑 24 小时以内的
那次，超过 24 小时的记为 missed 并跳到下一次（一次性任务则自动停用）。
"""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

SCHEDULES_FILE = "schedules.json"
GRACE_MINUTES = 24 * 60

_WEEKDAY_CN = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
_REPEAT_ALIASES = {
    "once": "once", "一次": "once", "一次性": "once",
    "daily": "daily", "每天": "daily", "每日": "daily",
    "weekly": "weekly", "每周": "weekly",
    "weekdays": "weekdays", "工作日": "weekdays",
}
_KIND_ALIASES = {
    "task": "task", "任务": "task", "执行": "task",
    "reminder": "reminder", "提醒": "reminder",
}
_WEEKDAY_ALIASES = {
    "1": 1, "一": 1, "周一": 1, "星期一": 1, "mon": 1, "monday": 1,
    "2": 2, "二": 2, "周二": 2, "星期二": 2, "tue": 2, "tuesday": 2,
    "3": 3, "三": 3, "周三": 3, "星期三": 3, "wed": 3, "wednesday": 3,
    "4": 4, "四": 4, "周四": 4, "星期四": 4, "thu": 4, "thursday": 4,
    "5": 5, "五": 5, "周五": 5, "星期五": 5, "fri": 5, "friday": 5,
    "6": 6, "六": 6, "周六": 6, "星期六": 6, "sat": 6, "saturday": 6,
    "7": 7, "日": 7, "天": 7, "周日": 7, "周天": 7, "星期日": 7, "星期天": 7, "sun": 7, "sunday": 7,
}

_LOCK = threading.RLock()
_TIME_RE = re.compile(r"^\s*(\d{1,2})\s*[:：]\s*(\d{1,2})\s*$")
_ID_RE = re.compile(r"^sch-(\d+)$")


class SchedulerError(ValueError):
    """计划参数不合法。消息直接给用户 / 模型看。"""


def _now_text(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def _parse_time(value: str) -> time:
    match = _TIME_RE.match(str(value or ""))
    if not match:
        raise SchedulerError("时间格式要像 09:00 或 21:30")
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise SchedulerError("时间超出范围：小时 0–23，分钟 0–59")
    return time(hour, minute)


def normalize_time(value: str) -> str:
    parsed = _parse_time(value)
    return f"{parsed.hour:02d}:{parsed.minute:02d}"


def normalize_repeat(value: str) -> str:
    key = str(value or "").strip().lower()
    if key not in _REPEAT_ALIASES:
        raise SchedulerError("repeat 只能是 once / daily / weekly / weekdays")
    return _REPEAT_ALIASES[key]


def normalize_kind(value: str) -> str:
    key = str(value or "").strip().lower()
    if key not in _KIND_ALIASES:
        raise SchedulerError("kind 只能是 task 或 reminder")
    return _KIND_ALIASES[key]


def _normalize_weekday(value: Any) -> int:
    key = str(value or "").strip().lower()
    if key not in _WEEKDAY_ALIASES:
        raise SchedulerError("weekday 要填 1–7（1=周一，7=周日）")
    return int(_WEEKDAY_ALIASES[key])


def _normalize_date(value: str) -> str:
    text = str(value or "").strip()
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise SchedulerError("date 要填 YYYY-MM-DD，例如 2026-11-24") from exc
    return parsed.isoformat()


def _parse_iso(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


@dataclass
class Schedule:
    id: str
    title: str
    prompt: str
    kind: str = "task"          # task = 交给 Agent 执行；reminder = 只发通知
    repeat: str = "daily"       # once | daily | weekly | weekdays
    time: str = "09:00"         # 本地时间 HH:MM
    weekday: int = 0            # 1=周一 … 7=周日，仅 weekly 使用
    date: str = ""              # YYYY-MM-DD，仅 once 使用
    mode: str = "work"          # task 用哪个档位
    enabled: bool = True
    next_run: str = ""          # 本地 naive ISO 时间
    last_run: str = ""
    last_status: str = ""       # running / done / error / notified / missed
    last_result: str = ""
    created: str = ""
    updated: str = ""

    def when_text(self) -> str:
        if self.repeat == "once":
            return f"{self.date} {self.time}（一次性）"
        if self.repeat == "weekly":
            day = _WEEKDAY_CN[self.weekday - 1] if 1 <= self.weekday <= 7 else "?"
            return f"每{day} {self.time}"
        if self.repeat == "weekdays":
            return f"工作日 {self.time}"
        return f"每天 {self.time}"

    def next_text(self) -> str:
        if not self.next_run:
            return "没有下一次"
        parsed = _parse_iso(self.next_run)
        return parsed.strftime("%Y-%m-%d %H:%M") if parsed else self.next_run

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Schedule | None":
        if not isinstance(raw, dict):
            return None
        allowed = {f.name for f in fields(cls)}
        data = {key: raw[key] for key in allowed if key in raw}
        try:
            item = cls(**data)
        except TypeError:
            return None
        item.id = str(item.id or "").strip()
        item.title = str(item.title or "").strip()
        item.prompt = str(item.prompt or "").strip()
        if not item.id or not item.title or not item.prompt:
            return None
        item.kind = "reminder" if item.kind == "reminder" else "task"
        item.repeat = item.repeat if item.repeat in {"once", "daily", "weekly", "weekdays"} else "daily"
        item.enabled = bool(item.enabled)
        try:
            item.time = normalize_time(item.time)
            item.weekday = int(item.weekday or 0)
        except (SchedulerError, TypeError, ValueError):
            return None
        return item


def compute_next(item: Schedule, after: datetime | None = None) -> datetime | None:
    """下一次触发时间，严格晚于 after（默认此刻）。"""
    after = after or datetime.now()
    if item.repeat not in {"once", "daily", "weekly", "weekdays"}:
        return None
    try:
        clock = _parse_time(item.time)
    except SchedulerError:
        return None

    if item.repeat == "once":
        try:
            day = date.fromisoformat(item.date)
        except (TypeError, ValueError):
            return None
        candidate = datetime.combine(day, clock)
        return candidate if candidate > after else None

    if item.repeat == "weekly":
        try:
            target = int(item.weekday) - 1
        except (TypeError, ValueError):
            return None
        if not (0 <= target <= 6):
            return None
        for offset in range(0, 8):
            day = after.date() + timedelta(days=offset)
            if day.weekday() != target:
                continue
            candidate = datetime.combine(day, clock)
            if candidate > after:
                return candidate
        return None

    if item.repeat == "weekdays":
        for offset in range(0, 8):
            day = after.date() + timedelta(days=offset)
            if day.weekday() >= 5:
                continue
            candidate = datetime.combine(day, clock)
            if candidate > after:
                return candidate
        return None

    # daily
    candidate = datetime.combine(after.date(), clock)
    if candidate <= after:
        candidate += timedelta(days=1)
    return candidate


class ScheduleStore:
    """`.data/schedules.json` 的读写与状态推进。线程安全，原子落盘。"""

    def __init__(self, data_dir: Path | str | None = None):
        self.path = Path(data_dir or ".data") / SCHEDULES_FILE

    # ---------- 底层读写 ----------

    def _read_unlocked(self) -> list[Schedule]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            # 坏文件先改名留底，不直接覆盖——至少还能人工救回来
            try:
                self.path.replace(self.path.with_name(self.path.name + ".bad"))
            except OSError:
                pass
            return []
        rows = raw.get("schedules", []) if isinstance(raw, dict) else []
        items: list[Schedule] = []
        for row in rows:
            item = Schedule.from_dict(row)
            if item is not None:
                items.append(item)
        return items

    def _write_unlocked(self, items: list[Schedule]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "schedules": [asdict(item) for item in items],
        }
        temp = self.path.with_name(self.path.name + ".tmp")
        temp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(temp, self.path)

    @staticmethod
    def _find(items: list[Schedule], sid: str) -> Schedule | None:
        wanted = str(sid or "").strip()
        return next((item for item in items if item.id == wanted), None)

    @staticmethod
    def _next_id(items: list[Schedule]) -> str:
        highest = 0
        for item in items:
            match = _ID_RE.match(item.id)
            if match:
                highest = max(highest, int(match.group(1)))
        return f"sch-{highest + 1:04d}"

    # ---------- 增删改查 ----------

    def add(
        self,
        title: str,
        prompt: str,
        *,
        kind: str = "task",
        repeat: str = "daily",
        time: str = "09:00",
        weekday: Any = None,
        date: str = "",
        mode: str = "work",
        now: datetime | None = None,
    ) -> Schedule:
        now = now or datetime.now()
        title = str(title or "").strip()[:80]
        prompt = str(prompt or "").strip()
        if not title:
            raise SchedulerError("缺少 title")
        if not prompt:
            raise SchedulerError("缺少 prompt（提醒正文或要执行的事）")
        if len(prompt) > 4000:
            raise SchedulerError("prompt 太长了（最多 4000 字）；长文请先落成文件")
        kind = normalize_kind(kind)
        repeat = normalize_repeat(repeat)
        clock = normalize_time(time)
        mode = str(mode or "work").strip() or "work"

        normalized_weekday = 0
        normalized_date = ""
        if repeat == "weekly":
            if weekday is None or weekday == "":
                raise SchedulerError("每周重复要填 weekday（1=周一 … 7=周日）")
            normalized_weekday = _normalize_weekday(weekday)
        elif repeat == "once":
            if not date:
                raise SchedulerError("一次性任务要填 date（YYYY-MM-DD）")
            normalized_date = _normalize_date(date)

        item = Schedule(
            id="",
            title=title,
            prompt=prompt,
            kind=kind,
            repeat=repeat,
            time=clock,
            weekday=normalized_weekday,
            date=normalized_date,
            mode=mode,
            enabled=True,
            created=_now_text(now),
            updated=_now_text(now),
        )
        next_at = compute_next(item, now)
        if next_at is None:
            if repeat == "once":
                raise SchedulerError("这个一次性时间已经过去了，换一个将来的时间")
            raise SchedulerError("算不出下一次触发时间，请检查时间设置")
        item.next_run = _now_text(next_at)

        with _LOCK:
            items = self._read_unlocked()
            item.id = self._next_id(items)
            items.append(item)
            self._write_unlocked(items)
        return item

    def list(self) -> list[Schedule]:
        with _LOCK:
            items = self._read_unlocked()
        return sorted(items, key=lambda item: (item.next_run or "9999", item.id))

    def get(self, sid: str) -> Schedule | None:
        with _LOCK:
            return self._find(self._read_unlocked(), sid)

    def remove(self, sid: str) -> bool:
        with _LOCK:
            items = self._read_unlocked()
            kept = [item for item in items if item.id != str(sid or "").strip()]
            if len(kept) == len(items):
                return False
            self._write_unlocked(kept)
            return True

    def set_enabled(
        self, sid: str, enabled: bool, now: datetime | None = None
    ) -> Schedule | None:
        now = now or datetime.now()
        with _LOCK:
            items = self._read_unlocked()
            item = self._find(items, sid)
            if item is None:
                return None
            item.enabled = bool(enabled)
            if item.enabled:
                next_at = compute_next(item, now)
                item.next_run = _now_text(next_at) if next_at else ""
                if next_at is None:
                    item.enabled = False
            item.updated = _now_text(now)
            self._write_unlocked(items)
            return item

    # ---------- 时间推进 ----------

    def expire_stale(
        self, now: datetime | None = None, grace_minutes: int = GRACE_MINUTES
    ) -> list[Schedule]:
        """把错过超过宽限期的计划记为 missed 并推进；返回被跳过的条目。"""
        now = now or datetime.now()
        cutoff = now - timedelta(minutes=max(0, int(grace_minutes)))
        expired: list[Schedule] = []
        with _LOCK:
            items = self._read_unlocked()
            changed = False
            for item in items:
                if not item.enabled or not item.next_run:
                    continue
                next_at = _parse_iso(item.next_run)
                if next_at is None or next_at >= cutoff:
                    continue
                item.last_status = "missed"
                item.last_result = (
                    f"超过 {max(1, int(grace_minutes) // 60)} 小时未运行，已跳过这一次"
                )
                item.updated = _now_text(now)
                if item.repeat == "once":
                    item.enabled = False
                    item.next_run = ""
                else:
                    next_at = compute_next(item, now)
                    item.next_run = _now_text(next_at) if next_at else ""
                    if next_at is None:
                        item.enabled = False
                expired.append(item)
                changed = True
            if changed:
                self._write_unlocked(items)
        return expired

    def due(
        self, now: datetime | None = None, grace_minutes: int = GRACE_MINUTES
    ) -> list[Schedule]:
        """已到点、且在宽限期内的启用计划。"""
        now = now or datetime.now()
        cutoff = now - timedelta(minutes=max(0, int(grace_minutes)))
        result: list[Schedule] = []
        with _LOCK:
            items = self._read_unlocked()
        for item in items:
            if not item.enabled or not item.next_run:
                continue
            next_at = _parse_iso(item.next_run)
            if next_at is None:
                continue
            if cutoff <= next_at <= now:
                result.append(item)
        return sorted(result, key=lambda item: (item.next_run, item.id))

    def claim(
        self,
        sid: str,
        now: datetime | None = None,
        status: str = "running",
        result: str = "",
    ) -> Schedule | None:
        """认领一次触发：记下这次时间，并把 next_run 推到下一次。

        一次性任务认领后自动停用。只有启用中的计划才能被认领。
        """
        now = now or datetime.now()
        with _LOCK:
            items = self._read_unlocked()
            item = self._find(items, sid)
            if item is None or not item.enabled:
                return None
            item.last_run = _now_text(now)
            item.last_status = str(status or "")
            item.last_result = str(result or "")[:300]
            item.updated = _now_text(now)
            if item.repeat == "once":
                item.enabled = False
                item.next_run = ""
            else:
                next_at = compute_next(item, now)
                item.next_run = _now_text(next_at) if next_at else ""
                if next_at is None:
                    item.enabled = False
            self._write_unlocked(items)
            return item

    def mark_result(self, sid: str, status: str, result: str = "") -> Schedule | None:
        """记录某次执行的结果，不动日程时间。"""
        with _LOCK:
            items = self._read_unlocked()
            item = self._find(items, sid)
            if item is None:
                return None
            item.last_status = str(status or "")[:20]
            item.last_result = str(result or "")[:300]
            item.updated = _now_text(datetime.now())
            self._write_unlocked(items)
            return item
