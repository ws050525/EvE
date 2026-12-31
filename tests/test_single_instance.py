"""单实例的测试：第二个实例应通知主实例并退出。

需要 QCoreApplication 才能收发本地套接字；不弹窗口。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CHECKS = []


def case(fn):
    CHECKS.append(fn)
    return fn


@case
def second_instance_notifies_the_first():
    from PySide6.QtCore import QCoreApplication

    from eve_ui.single_instance import SingleInstance

    app = QCoreApplication.instance() or QCoreApplication([])
    name = "eve-single-instance-test"
    first = SingleInstance(name=name)
    assert first.try_lock() is True, "第一个实例应该拿到锁"
    got = []
    first.activated.connect(lambda: got.append(1))
    second = SingleInstance(name=name)
    assert second.try_lock() is False, "第二个实例不该拿到锁"
    for _ in range(50):
        app.processEvents()
        if got:
            break
    first.release()
    assert got, "主实例应该收到 activated 信号"
    # 释放后新的实例可以重新拿到锁
    third = SingleInstance(name=name)
    assert third.try_lock() is True, "主实例退出后应该能重新拿到锁"
    third.release()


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
