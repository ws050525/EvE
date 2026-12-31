"""全局快捷键的测试：组合键解析。

不真的触发按键，只验证解析结果和非法输入的拒绝。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eve_ui.hotkey import MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, parse_hotkey

CHECKS = []


def case(fn):
    CHECKS.append(fn)
    return fn


@case
def parses_ctrl_alt_letter():
    assert parse_hotkey("ctrl+alt+e") == (MOD_CONTROL | MOD_ALT, ord("E"))
    assert parse_hotkey("Ctrl + Alt + E") == (MOD_CONTROL | MOD_ALT, ord("E"))


@case
def parses_modifier_variants_and_specials():
    assert parse_hotkey("ctrl+shift+space") == (MOD_CONTROL | MOD_SHIFT, 0x20)
    assert parse_hotkey("win+f12") == (MOD_WIN, 0x70 + 11)
    assert parse_hotkey("alt+5") == (MOD_ALT, ord("5"))


@case
def rejects_garbage():
    assert parse_hotkey("") is None
    assert parse_hotkey("ctrl+alt") is None
    assert parse_hotkey("ctrl+alt+不存在") is None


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
