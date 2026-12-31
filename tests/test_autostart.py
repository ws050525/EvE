"""开机自启动的测试：命令行拼装。

不真的写注册表（那属于用户环境设置），只验证要写进去的命令长什么样。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eve_core import autostart

CHECKS = []


def case(fn):
    CHECKS.append(fn)
    return fn


@case
def command_points_to_gui_with_background_flag():
    cmd = autostart.command(Path(r"D:\1\EVE"))
    assert "eve_gui.py" in cmd, cmd
    assert "--background" in cmd, cmd
    assert cmd.count('"') >= 4, f"两个路径都要加引号: {cmd}"


@case
def command_prefers_pythonw_for_silent_start():
    cmd = autostart.command()
    # 只要 pythonw.exe 存在，就应当用它（否则会弹出黑色控制台）
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if pythonw.exists():
        assert "pythonw.exe" in cmd.lower(), cmd


@case
def is_enabled_returns_bool():
    assert isinstance(autostart.is_enabled(), bool)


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
