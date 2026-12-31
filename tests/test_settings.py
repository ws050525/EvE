"""设置对话框的测试：开机自启动复选框的接线与失败回滚。

不碰真实注册表——回调是假的；真实的 enable / disable 由 `test_autostart.py`
和手动探针覆盖。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CHECKS = []


def case(fn):
    CHECKS.append(fn)
    return fn


@case
def toggling_calls_callback_and_syncs_checkbox():
    from PySide6.QtWidgets import QApplication

    from eve_ui.main_window import SettingsDialog

    app = QApplication.instance() or QApplication([])
    calls = []

    def apply(checked):
        calls.append(checked)
        return checked, "开机自启动已开启" if checked else "开机自启动已关闭"

    dialog = SettingsDialog(False, apply)
    assert not dialog.autostart.isChecked()
    dialog.autostart.setChecked(True)
    assert calls == [True]
    assert dialog.autostart.isChecked(), "成功后复选框应保持勾选"
    assert "已开启" in dialog.note.text(), dialog.note.text()
    dialog.autostart.setChecked(False)
    assert calls == [True, False]
    assert not dialog.autostart.isChecked()
    assert "已关闭" in dialog.note.text(), dialog.note.text()
    dialog.close()


@case
def failed_toggle_reverts_checkbox_and_reports_error():
    from PySide6.QtWidgets import QApplication

    from eve_ui import theme
    from eve_ui.main_window import SettingsDialog

    app = QApplication.instance() or QApplication([])

    def reject(checked):
        return False, "设置开机自启动失败：测试错误"

    dialog = SettingsDialog(False, reject)
    dialog.autostart.setChecked(True)
    assert not dialog.autostart.isChecked(), "失败后要恢复成系统真实状态"
    assert "失败" in dialog.note.text(), dialog.note.text()
    assert theme.DANGER in dialog.note.styleSheet()
    dialog.close()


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
