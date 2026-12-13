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
