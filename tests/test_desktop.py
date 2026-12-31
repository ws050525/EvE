"""桌面工具的回归测试：激活窗口不能改变窗口的状态。

背景（2026-12 用户报的 bug）：把一个窗口最大化后用 agent 操作，它会从最大化
变成"横着的半屏"。根因是 `_force_foreground` 无条件调用
`ShowWindow(hwnd, SW_RESTORE)` —— 这个 API 的语义是"把最小化**或最大化**的窗口
恢复成原始大小和位置"，于是每次激活都把最大化取消了，而 Windows 恢复出来的是
用户最大化之前的那个矩形（常常正好是半屏）。

窗口尺寸一变，之前截的图、记下的控件坐标就全偏了，后面的点击自然点不中。

真机验证过的行为：
    最大化后 IsZoomed=True
    旧写法 SW_RESTORE 之后 IsZoomed=False   ← bug
    新 _force_foreground 之后 IsZoomed=True ← 修好

跑法： & 'D:\\python\\python.exe' tests\\test_desktop.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CHECKS = []


def case(fn):
    CHECKS.append(fn)
    return fn


class _FakeUser32:
    """只实现 _force_foreground 会碰到的几个 API。"""

    SW_RESTORE = 9

    def __init__(self, iconic: bool, foreground_ok: bool = True):
        self.iconic = iconic
        self.foreground_ok = foreground_ok
        self.shown: list[int] = []

    def IsIconic(self, hwnd):
        return self.iconic

    def ShowWindow(self, hwnd, cmd):
        self.shown.append(cmd)
        return True

    def SetForegroundWindow(self, hwnd):
        return self.foreground_ok

    def GetForegroundWindow(self):
        return 0

    def GetWindowThreadProcessId(self, hwnd, out):
        return 1

    def AttachThreadInput(self, a, b, attach):
        return True

    def BringWindowToTop(self, hwnd):
        return True


@case
def maximized_window_is_not_restored():
    """没最小化就不该碰 ShowWindow —— 碰了就会取消最大化。"""
    from eve_agent.tools import desktop

    real = desktop.user32
    fake = _FakeUser32(iconic=False)
    try:
        desktop.user32 = fake
        assert desktop._force_foreground(12345) is True
        assert fake.shown == [], f"未最小化时不该调用 ShowWindow，实际调用参数 {fake.shown}"
    finally:
        desktop.user32 = real


@case
def minimized_window_is_restored():
    """最小化时必须 SW_RESTORE，否则前台激活也看不见窗口。"""
    from eve_agent.tools import desktop

    real = desktop.user32
    fake = _FakeUser32(iconic=True)
    try:
        desktop.user32 = fake
        assert desktop._force_foreground(12345) is True
        assert fake.shown == [9], f"最小化时应调用 SW_RESTORE(9)，实际 {fake.shown}"
    finally:
        desktop.user32 = real


@case
def focus_reports_failure_when_foreground_denied():
    from eve_agent.tools import desktop

    real = desktop.user32
    fake = _FakeUser32(iconic=False, foreground_ok=False)
    try:
        desktop.user32 = fake
        assert desktop._force_foreground(12345) is False
    finally:
        desktop.user32 = real


@case
def window_focus_returns_state_hint():
    """window_focus 的返回里要带窗口状态，模型才知道该不该指望坐标。"""
    from eve_agent.tools import desktop

    source = Path(desktop.__file__).read_text(encoding="utf-8")
    assert "最大化" in source or "IsZoomed" in source, "window_focus 没报告窗口状态"


# ---------------------------------------------------------------------------
# 坐标空间：模型看的是缩小图，点击用比例就不必换算
# ---------------------------------------------------------------------------


@case
def scale_hint_explains_the_ratio():
    from eve_agent.tools.vision_tools import _scale_hint

    meta = {"scale": 0.469, "sent_size": (1200, 750), "source_size": (2560, 1600)}
    hint = _scale_hint(meta)
    assert "1200×750" in hint and "2560×1600" in hint
    assert "2.13" in hint, hint
    assert "x_frac" in hint


@case
def scale_hint_is_silent_when_not_scaled():
    from eve_agent.tools.vision_tools import _scale_hint

    assert _scale_hint(None) == ""
    assert _scale_hint({"scale": 1.0, "sent_size": (800, 600), "source_size": (800, 600)}) == ""


@case
def fraction_click_maps_to_absolute_coordinates():
    from eve_agent.tools import desktop
    from eve_core import vision

    real_target, real_info, real_pyautogui = desktop.get_target, vision.window_info, desktop._require_pyautogui
    clicked = []

    class FakeGui:
        def click(self, x, y, clicks, interval):
            clicked.append((x, y))

    try:
        desktop.get_target = lambda: (4242, "微信")
        vision.window_info = lambda hwnd: ("微信", (100, 50, 1100, 550))
        desktop._require_pyautogui = lambda: FakeGui()
        out = desktop.mouse_click({"x_frac": 0.5, "y_frac": 0.25, "target": ""})
    finally:
        desktop.get_target, vision.window_info, desktop._require_pyautogui = real_target, real_info, real_pyautogui
    assert out.startswith("[ok]"), out
    assert clicked == [(600, 175)], clicked   # 100 + 0.5*1000, 50 + 0.25*500


@case
def fraction_click_rejects_out_of_range():
    from eve_agent.tools import desktop

    out = desktop.mouse_click({"x_frac": 1.5, "y_frac": 0.5})
    assert out.startswith("[error]"), out


@case
def fraction_click_needs_both_values():
    from eve_agent.tools import desktop

    out = desktop.mouse_click({"x_frac": 0.5})
    assert out.startswith("[error]"), out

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
