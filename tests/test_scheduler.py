"""定时任务核心的测试：时间计算、落盘、状态推进、工具增删查。

不启动界面，也不调用模型。时间一律注入，避免测试依赖运行时的当前时刻。
"""

import sys
import tempfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eve_core.scheduler import (  # noqa: E402
    Schedule,
    SchedulerError,
    ScheduleStore,
    compute_next,
)

CHECKS = []


def case(fn):
    CHECKS.append(fn)
    return fn


@case
def daily_next_run_is_strictly_future():
    item = Schedule(id="x", title="喝水", prompt="喝杯水", repeat="daily", time="09:00")
    monday = datetime(2026, 11, 23, 8, 0)
    assert compute_next(item, monday) == datetime(2026, 11, 23, 9, 0)
    # 正好到点的那一刻不算“未来”，推到明天，避免同一分钟反复触发
    assert compute_next(item, datetime(2026, 11, 23, 9, 0)) == datetime(2026, 11, 24, 9, 0)
    assert compute_next(item, datetime(2026, 11, 23, 10, 0)) == datetime(2026, 11, 24, 9, 0)


@case
def weekly_and_weekdays_skip_to_right_day():
    friday = Schedule(
        id="x", title="周报", prompt="写周报", repeat="weekly", weekday=5, time="17:00"
    )
    # 2026-11-23 是周一，本周五就是 11-27
    assert compute_next(friday, datetime(2026, 11, 23, 8, 0)) == datetime(2026, 11, 27, 17, 0)
    # 周五 17:00 已过 → 下周五
    assert compute_next(friday, datetime(2026, 11, 27, 17, 0)) == datetime(2026, 12, 4, 17, 0)

    workdays = Schedule(
        id="x", title="日报", prompt="写日报", repeat="weekdays", time="09:00"
    )
    # 周五下班后 → 下周一早上（跳过周末）
    assert compute_next(workdays, datetime(2026, 11, 27, 18, 0)) == datetime(2026, 11, 30, 9, 0)


@case
def once_only_fires_before_its_deadline():
    once = Schedule(
        id="x", title="开会", prompt="三点开会", repeat="once", date="2026-11-24", time="15:00"
    )
    assert compute_next(once, datetime(2026, 11, 23, 8, 0)) == datetime(2026, 11, 24, 15, 0)
    assert compute_next(once, datetime(2026, 11, 24, 15, 0)) is None


@case
def add_validates_inputs():
    with tempfile.TemporaryDirectory() as tmp:
        store = ScheduleStore(tmp)
        now = datetime(2026, 11, 23, 8, 0)
        for kwargs, needle in (
            ({"title": "", "prompt": "x"}, "title"),
            ({"title": "t", "prompt": "x", "time": "25:00"}, "时间"),
            ({"title": "t", "prompt": "x", "time": "9点"}, "时间"),
            ({"title": "t", "prompt": "x", "repeat": "weekly", "weekday": None}, "weekday"),
            ({"title": "t", "prompt": "x", "repeat": "once", "date": "2026-01-01", "time": "09:00"}, "过去"),
            ({"title": "t", "prompt": "x", "repeat": "monthly"}, "repeat"),
            ({"title": "t", "prompt": "x", "kind": "bad"}, "kind"),
        ):
            try:
                store.add(kwargs.pop("title"), kwargs.pop("prompt"), now=now, **kwargs)
            except SchedulerError as exc:
                assert needle.lower() in str(exc).lower(), (kwargs, str(exc))
            else:
                raise AssertionError(f"应该拒绝：{kwargs}")
        assert not store.list(), "非法输入不能落盘"


@case
def store_roundtrip_and_claim_advances():
    with tempfile.TemporaryDirectory() as tmp:
        store = ScheduleStore(tmp)
        now = datetime(2026, 11, 23, 8, 0)
        first = store.add("喝水", "起来喝杯水", kind="reminder", repeat="daily", time="09:00", now=now)
        second = store.add("周报", "写周报", repeat="weekly", weekday=5, time="17:00", now=now)
        assert first.id == "sch-0001" and second.id == "sch-0002"
        assert store.path.exists()

        reread = ScheduleStore(tmp)
        assert reread.get(first.id).title == "喝水"
        assert reread.get(second.id).when_text() == "每周五 17:00"

        due = reread.due(datetime(2026, 11, 23, 9, 1))
        assert [item.id for item in due] == [first.id]
        claimed = reread.claim(first.id, now=datetime(2026, 11, 23, 9, 1), status="running")
        assert claimed is not None
        assert claimed.last_status == "running"
        assert claimed.next_run == "2026-11-24T09:00:00"
        assert not reread.due(datetime(2026, 11, 23, 9, 2)), "同一次触发不能被认领两次"

        reread.mark_result(first.id, "done", "已经提醒过了，这是一段测试结果")
        done = reread.get(first.id)
        assert done.last_status == "done" and "测试结果" in done.last_result


@case
def once_schedule_disables_after_claim():
    with tempfile.TemporaryDirectory() as tmp:
        store = ScheduleStore(tmp)
        now = datetime(2026, 11, 23, 8, 0)
        item = store.add("开会", "三点开会", kind="reminder", repeat="once", date="2026-11-24", time="15:00", now=now)
        claimed = store.claim(item.id, now=datetime(2026, 11, 24, 15, 1))
        assert claimed.enabled is False
        assert claimed.next_run == ""
        assert claimed.last_run.startswith("2026-11-24T15:01")
        assert store.claim(item.id, now=datetime(2026, 11, 24, 15, 2)) is None


@case
def stale_schedules_are_skipped_not_caught_up_forever():
    with tempfile.TemporaryDirectory() as tmp:
        store = ScheduleStore(tmp)
        now = datetime(2026, 11, 23, 8, 0)
        daily = store.add("喝水", "喝水", kind="reminder", repeat="daily", time="09:00", now=now)
        once = store.add("开会", "开会", kind="reminder", repeat="once", date="2026-11-23", time="10:00", now=now)

        # 刚过 23 小时：还在宽限期内，应能补跑
        assert store.expire_stale(datetime(2026, 11, 24, 8, 0)) == []
        assert {item.id for item in store.due(datetime(2026, 11, 24, 8, 0))} == {daily.id, once.id}

        # 过了 25 小时：错过太久，跳过并推进
        expired = store.expire_stale(datetime(2026, 11, 25, 10, 0))
        assert {item.id for item in expired} == {daily.id, once.id}
        missed_daily = store.get(daily.id)
        assert missed_daily.last_status == "missed"
        assert missed_daily.enabled is True
        assert missed_daily.next_run == "2026-11-26T09:00:00"
        missed_once = store.get(once.id)
        assert missed_once.last_status == "missed" and missed_once.enabled is False
        # 跳过的这一次不会再被触发
        assert store.due(datetime(2026, 11, 25, 10, 0)) == []


@case
def toggle_and_remove():
    with tempfile.TemporaryDirectory() as tmp:
        store = ScheduleStore(tmp)
        now = datetime(2026, 11, 23, 8, 0)
        item = store.add("喝水", "喝水", kind="reminder", repeat="daily", time="09:00", now=now)
        off = store.set_enabled(item.id, False, now=now)
        assert off.enabled is False
        assert store.due(datetime(2026, 11, 23, 9, 1)) == []
        on = store.set_enabled(item.id, True, now=datetime(2026, 11, 23, 10, 0))
        assert on.enabled is True and on.next_run == "2026-11-24T09:00:00"
        assert store.remove(item.id) is True
        assert store.remove(item.id) is False
        assert store.get(item.id) is None


@case
def schedule_tools_add_list_toggle_remove():
    from eve_agent.tools.registry import ToolRegistry
    from eve_agent.tools.schedule_tools import register_schedules

    with tempfile.TemporaryDirectory() as tmp:
        cfg = SimpleNamespace(
            data_dir=Path(tmp),
            modes={"chat": object(), "desktop": object(), "work": object()},
        )
        registry = ToolRegistry()
        register_schedules(registry, cfg)
        allowed = {"schedule_add", "schedule_list", "schedule_remove", "schedule_toggle"}

        added = registry.dispatch(
            "schedule_add",
            {
                "title": "喝水",
                "prompt": "起来喝杯水",
                "kind": "reminder",
                "repeat": "daily",
                "time": "23:59",
            },
            allowed=allowed,
        )
        assert added.startswith("[ok]") and "sch-0001" in added, added

        listed = registry.dispatch("schedule_list", {}, allowed=allowed)
        assert "喝水" in listed and "每天 23:59" in listed, listed

        off = registry.dispatch(
            "schedule_toggle", {"id": "sch-0001", "enabled": False}, allowed=allowed
        )
        assert "已停用" in off, off

        missing = registry.dispatch("schedule_remove", {"id": "sch-9999"}, allowed=allowed)
        assert missing.startswith("[error]"), missing
        removed = registry.dispatch("schedule_remove", {"id": "sch-0001"}, allowed=allowed)
        assert removed.startswith("[ok]"), removed
        assert "还没有" in registry.dispatch("schedule_list", {}, allowed=allowed)

        bad_mode = registry.dispatch(
            "schedule_add",
            {
                "title": "周报",
                "prompt": "写周报",
                "kind": "task",
                "repeat": "daily",
                "time": "23:59",
                "mode": "不存在的档位",
            },
            allowed=allowed,
        )
        assert bad_mode.startswith("[error]") and "档位" in bad_mode, bad_mode


def main() -> int:
    failed = 0
    for fn in CHECKS:
        try:
            fn()
            print(f"  ok   {fn.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"  FAIL {fn.__name__}: {exc}")
        except Exception as exc:
            failed += 1
            print(f"  ERR  {fn.__name__}: {type(exc).__name__}: {exc}")
    total = len(CHECKS)
    print(f"{total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
