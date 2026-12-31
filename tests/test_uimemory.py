"""界面长期记忆的测试：相对坐标、验证失败淘汰、跨程序隔离。

刻意不依赖真实窗口：这一层是纯数据 + 纯算术，可以全部离线测。
真机上的闭环（记住 → 下次裁小块验证 → 直接点击）在 .tmp 里的探针脚本里跑过。

跑法： & 'D:\\python\\python.exe' tests\\test_uimemory.py
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eve_core.uimemory import MAX_MISSES, UiMemory

CHECKS = []

WINDOW = (100, 50, 1100, 700)  # 1000 x 650


def case(fn):
    CHECKS.append(fn)
    return fn


def fresh() -> UiMemory:
    folder = tempfile.mkdtemp()
    return UiMemory(data_dir=folder, path=Path(folder) / "ui_memory.json")


@case
def remember_stores_relative_coordinates():
    memory = fresh()
    memory.remember("notepad.exe|Notepad", "文件", "文件", (120, 75), WINDOW)
    spot = memory.recall("notepad.exe|Notepad", "文件")
    assert spot is not None
    # (120-100)/1000 = 0.02，(75-50)/650 ≈ 0.038
    assert abs(spot.fx - 0.02) < 0.001, spot.fx
    assert abs(spot.fy - 0.0385) < 0.002, spot.fy
    assert memory.to_absolute(spot, WINDOW) == (120, 75)


@case
def relative_coordinates_survive_resize():
    """窗口最大化/改尺寸之后，相对位置仍然指得对。"""
    memory = fresh()
    memory.remember("app.exe|Cls", "确定", "确定", (120, 75), WINDOW)
    spot = memory.recall("app.exe|Cls", "确定")
    bigger = (0, 0, 2000, 1300)
    x, y = memory.to_absolute(spot, bigger)
    assert (x, y) == (40, 50), (x, y)


@case
def lookup_ignores_case_and_spaces():
    memory = fresh()
    memory.remember("a.exe|A", "Save As", "Save As", (300, 200), WINDOW)
    assert memory.recall("a.exe|A", "  save as ") is not None


@case
def different_apps_do_not_share():
    memory = fresh()
    memory.remember("a.exe|A", "文件", "文件", (150, 80), WINDOW)
    assert memory.recall("b.exe|B", "文件") is None


@case
def coordinates_outside_window_are_not_stored():
    memory = fresh()
    memory.remember("a.exe|A", "按钮", "按钮", (9999, 9999), WINDOW)
    assert memory.recall("a.exe|A", "按钮") is None


@case
def repeated_misses_evict_the_entry():
    memory = fresh()
    memory.remember("a.exe|A", "确定", "确定", (200, 100), WINDOW)
    memory.miss("a.exe|A", "确定")
    assert memory.recall("a.exe|A", "确定") is not None, "一次失败还不该删"
    for _ in range(MAX_MISSES - 1):
        memory.miss("a.exe|A", "确定")
    assert memory.recall("a.exe|A", "确定") is None, "连续失败应当淘汰"


@case
def a_hit_resets_the_miss_counter():
    memory = fresh()
    memory.remember("a.exe|A", "确定", "确定", (200, 100), WINDOW)
    memory.miss("a.exe|A", "确定")
    memory.hit("a.exe|A", "确定")
    memory.miss("a.exe|A", "确定")
    assert memory.recall("a.exe|A", "确定") is not None, "重新用成功后不该被淘汰"


@case
def memory_survives_restart():
    memory = fresh()
    memory.remember("a.exe|A", "确定", "确定", (200, 100), WINDOW)
    again = UiMemory(data_dir=memory.data_dir, path=memory.path)
    spot = again.recall("a.exe|A", "确定")
    assert spot is not None and spot.text == "确定"


@case
def crop_rect_wraps_the_spot_with_margin():
    memory = fresh()
    memory.remember("a.exe|A", "确定", "确定", (500, 300), WINDOW, box=(480, 290, 540, 310))
    spot = memory.recall("a.exe|A", "确定")
    left, top, right, bottom = memory.crop_rect(spot, WINDOW)
    assert left < 500 < right and top < 300 < bottom
    assert right - left >= 40 and bottom - top >= 24, (left, top, right, bottom)
    # 不能裁出窗口之外
    assert left >= WINDOW[0] and top >= WINDOW[1]
    assert right <= WINDOW[2] and bottom <= WINDOW[3]




# ---------------------------------------------------------------------------
# 开关：ui_memory = false 时必须是"模块不存在"的代码路径（对照实验的前提）
# ---------------------------------------------------------------------------


@case
def switch_off_means_no_memory_at_all():
    from types import SimpleNamespace

    from eve_core import uimemory
    import tempfile

    folder = tempfile.mkdtemp()
    cfg = SimpleNamespace(ui_memory=False, data_dir=folder)
    assert uimemory.configure(cfg) is None
    assert uimemory.current() is None
    # 关掉时不该有任何文件被创建
    assert not (Path(folder) / "ui_memory.json").exists()

    cfg_on = SimpleNamespace(ui_memory=True, data_dir=folder)
    assert uimemory.configure(cfg_on) is not None


@case
def click_without_label_is_not_remembered():
    """没有 target 的点击记不下来——光有坐标，下次不知道它是点什么的。"""
    from types import SimpleNamespace

    from eve_core import uimemory
    from eve_agent.tools import desktop
    import tempfile

    folder = tempfile.mkdtemp()
    uimemory.configure(SimpleNamespace(ui_memory=True, data_dir=folder))
    desktop._remember_click("", 100, 100)
    assert not (Path(folder) / "ui_memory.json").exists()


@case
def labelled_click_is_remembered_with_relative_coords():
    from types import SimpleNamespace

    from eve_core import uimemory, vision
    from eve_agent.tools import desktop
    import tempfile

    folder = tempfile.mkdtemp()
    memory = uimemory.configure(SimpleNamespace(ui_memory=True, data_dir=folder))
    real_target, real_info, real_ident = desktop.get_target, vision.window_info, desktop.window_identity
    try:
        desktop.get_target = lambda: (4242, "微信")
        vision.window_info = lambda hwnd: ("微信", (0, 0, 1000, 500))
        desktop.window_identity = lambda hwnd: "wechat.exe|WeChatMainWndForPC"
        desktop._remember_click("文件传输助手", 740, 90)
    finally:
        desktop.get_target, vision.window_info, desktop.window_identity = real_target, real_info, real_ident
    spot = memory.recall("wechat.exe|WeChatMainWndForPC", "文件传输助手")
    assert spot is not None, "带标签的点击应该被记住"
    assert abs(spot.fx - 0.74) < 0.001 and abs(spot.fy - 0.18) < 0.001, (spot.fx, spot.fy)


@case
def list_for_app_prefers_often_used():
    memory = fresh()
    memory.remember("a.exe|A", "搜索", "搜索", (100, 100), WINDOW)
    memory.remember("a.exe|A", "发送", "发送", (200, 200), WINDOW)
    memory.hit("a.exe|A", "发送")
    memory.hit("a.exe|A", "发送")
    spots = memory.list_for_app("a.exe|A")
    assert spots[0].target == "发送", [s.target for s in spots]
    assert memory.list_for_app("b.exe|B") == []




@case
def recall_tolerates_different_wording():
    """模型每次措辞不同（"搜索框" / "网易云顶部搜索输入框"），不能因此查不到。"""
    memory = fresh()
    memory.remember("netease.exe|X", "网易云搜索框", "搜索", (500, 100), WINDOW)
    for probe in ("搜索框", "网易云顶部搜索输入框"):
        hit = memory.recall("netease.exe|X", probe)
        assert hit is not None, probe
        assert hit.target == "网易云搜索框"


@case
def same_position_is_not_remembered_twice():
    """同一个控件换了名字、坐标差几像素，不该变成两条。"""
    memory = fresh()
    memory.remember("netease.exe|X", "网易云搜索框", "搜索", (500, 100), WINDOW)
    memory.remember("netease.exe|X", "顶部搜索输入框", "搜索", (505, 102), WINDOW)
    assert memory.stats()["total"] == 1, memory.stats()


@case
def unrelated_targets_still_miss():
    memory = fresh()
    memory.remember("netease.exe|X", "网易云搜索框", "搜索", (500, 100), WINDOW)
    assert memory.recall("netease.exe|X", "播放按钮") is None


# ---------------------------------------------------------------------------
# P1：可观测——这一轮记忆到底帮了多少忙
# ---------------------------------------------------------------------------


@case
def session_counts_and_summary():
    from eve_core import uimemory

    uimemory.reset_session()
    memory = fresh()
    memory.remember("netease.exe|X", "搜索框", "搜索框", (500, 100), WINDOW)
    memory.recall("netease.exe|X", "搜索框")          # 命中
    memory.recall("netease.exe|X", "播放按钮")        # 未命中
    uimemory.note("verified")
    uimemory.note("injected")
    snap = uimemory.session()
    assert snap["recall_hit"] == 1, snap
    assert snap["recall_miss"] == 1, snap
    assert snap["verified"] == 1 and snap["injected"] == 1
    line = uimemory.summary_line()
    assert "验证命中 1" in line and "注入 1" in line, line

    uimemory.reset_session()
    assert uimemory.summary_line() == "" and not any(uimemory.session().values())


@case
def new_entry_counts_as_learned_but_merge_does_not():
    from eve_core import uimemory

    uimemory.reset_session()
    memory = fresh()
    memory.remember("a.exe|A", "搜索框", "搜索框", (500, 100), WINDOW)
    assert uimemory.session()["learned"] == 1
    # 同一位置换个名字：算合并，不算新学
    memory.remember("a.exe|A", "顶部搜索框", "搜索框", (501, 101), WINDOW)
    assert uimemory.session()["learned"] == 1, "合并到已有位置不应再算新学"

@case
def ui_find_memory_hit_returns_without_touching_ocr():
    """集成路径：ui_find 命中记忆要能真的返回坐标，且计数 +1。

    之前这条分支里调了个不存在的 _note_memory，真跑才炸 NameError——
    单测只覆盖了 UiMemory 本身，没走过 ui_find。
    """
    import tempfile
    from types import SimpleNamespace

    from eve_agent.tools import desktop, vision_tools
    from eve_core import ocr, uimemory, vision

    folder = tempfile.mkdtemp()
    cfg = SimpleNamespace(ui_memory=True, data_dir=folder)
    uimemory.reset_session()
    memory = uimemory.configure(cfg)
    memory.remember("calc.exe|Calc", "搜索框", "搜索框", (600, 175), (100, 50, 1100, 550))

    class FakeShot:
        path = Path("fake.png")
        origin = (100, 50)
        size = (1000, 500)
        window = "计算器"

    real = (vision.capture, vision.window_info, desktop.window_identity,
            vision_tools._target_hwnd, ocr.read_boxes_region, vision_tools._cloud_provider)
    try:
        vision.capture = lambda **kw: FakeShot()
        vision.window_info = lambda hwnd: ("计算器", (100, 50, 1100, 550))
        desktop.window_identity = lambda hwnd: "calc.exe|Calc"
        vision_tools._target_hwnd = lambda: 4242
        ocr.read_boxes_region = lambda path, rect: [{"text": "搜索框", "box": (580, 165, 620, 185), "cx": 600, "cy": 175}]
        vision_tools._cloud_provider = lambda getter=None: object()
        out = vision_tools._ui_find({"target": "搜索框"}, None, cfg)
    finally:
        (vision.capture, vision.window_info, desktop.window_identity,
         vision_tools._target_hwnd, ocr.read_boxes_region, vision_tools._cloud_provider) = real
    assert out.startswith("[ok]"), out
    assert "记得" in out, out
    assert uimemory.session()["verified"] == 1, uimemory.session()

# ---------------------------------------------------------------------------
# P2：让记忆"会老"——程序更新作废、太久不用过期
# ---------------------------------------------------------------------------


@case
def exe_update_purges_that_app_only():
    memory = fresh()
    memory.remember("a.exe|A", "搜索", "搜索", (300, 150), WINDOW, exe_stamp=100.0)
    memory.remember("b.exe|B", "搜索", "搜索", (300, 150), WINDOW, exe_stamp=200.0)
    removed = memory.validate_app("a.exe|A", 200.0)   # exe 变了
    assert removed == 1, removed
    assert memory.recall("a.exe|A", "搜索") is None
    assert memory.recall("b.exe|B", "搜索") is not None, "别的程序不该被连带清掉"


@case
def unchanged_exe_keeps_the_memory():
    memory = fresh()
    memory.remember("a.exe|A", "搜索", "搜索", (300, 150), WINDOW, exe_stamp=100.0)
    assert memory.validate_app("a.exe|A", 100.0) == 0
    spot = memory.recall("a.exe|A", "搜索")
    assert spot is not None and spot.exe_stamp == 100.0


@case
def legacy_entries_adopt_first_seen_stamp():
    """老数据没有版本戳：第一次见到时认领，而不是全部清掉。"""
    from types import SimpleNamespace
    import tempfile

    from eve_core import uimemory

    folder = tempfile.mkdtemp()
    memory = uimemory.UiMemory(data_dir=folder, path=Path(folder) / "ui_memory.json")
    memory.remember("a.exe|A", "搜索", "搜索", (300, 150), WINDOW)   # 不带版本戳
    assert memory.validate_app("a.exe|A", 123.0) == 0
    spot = memory.recall("a.exe|A", "搜索")
    assert spot is not None and spot.exe_stamp == 123.0
    # 认领之后再变，就该清掉
    assert memory.validate_app("a.exe|A", 124.0) == 1


@case
def stale_entries_expire_on_load():
    from datetime import datetime, timedelta
    import json
    import tempfile

    from eve_core import uimemory

    folder = tempfile.mkdtemp()
    path = Path(folder) / "ui_memory.json"
    old = (datetime.now() - timedelta(days=uimemory.TTL_DAYS + 5)).isoformat(timespec="seconds")
    fresh_ts = datetime.now().isoformat(timespec="seconds")
    path.write_text(json.dumps({"version": 1, "spots": [
        {"app": "a.exe|A", "target": "历史记录", "text": "历史记录", "fx": 0.3, "fy": 0.2, "updated": old},
        {"app": "a.exe|A", "target": "发送按钮", "text": "发送按钮", "fx": 0.5, "fy": 0.5, "updated": fresh_ts},
    ]}, ensure_ascii=False), encoding="utf-8")
    memory = uimemory.UiMemory(data_dir=folder, path=path)
    assert memory.recall("a.exe|A", "历史记录") is None, "超过 TTL 的条目应该被丢掉"
    assert memory.recall("a.exe|A", "发送按钮") is not None


@case
def remember_stores_exe_stamp():
    memory = fresh()
    memory.remember("a.exe|A", "搜索", "搜索", (300, 150), WINDOW, exe_stamp=1234.5)
    assert memory.recall("a.exe|A", "搜索").exe_stamp == 1234.5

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
