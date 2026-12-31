"""全局快捷键：窗口不在前台也能把伊芙叫出来。

用 Windows 的 RegisterHotKey + 原生事件过滤器。不用第三方库，也不装键盘钩子
（全局钩子会被安全软件盯上，而且更容易拖慢系统）。
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
HOTKEY_ID = 0xE7E1


def parse_hotkey(text: str) -> tuple[int, int] | None:
    """把 "ctrl+alt+e" 解析成 (修饰键掩码, 虚拟键码)。不合法返回 None。"""
    parts = [p.strip().lower() for p in (text or "").replace(" ", "").split("+") if p.strip()]
    if not parts:
        return None
    mods = 0
    key = ""
    for part in parts:
        if part in {"ctrl", "control"}:
            mods |= MOD_CONTROL
        elif part == "alt":
            mods |= MOD_ALT
        elif part == "shift":
            mods |= MOD_SHIFT
        elif part in {"win", "super"}:
            mods |= MOD_WIN
        else:
            key = part
    if not key:
        return None
    if len(key) == 1 and key.isalpha():
        return mods, ord(key.upper())
    if len(key) == 1 and key.isdigit():
        return mods, ord(key)
    if key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 12:
        return mods, 0x70 + int(key[1:]) - 1
    special = {"space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B}
    if key in special:
        return mods, special[key]
    return None


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wt.HWND),
        ("message", wt.UINT),
        ("wParam", wt.WPARAM),
        ("lParam", wt.LPARAM),
        ("time", wt.DWORD),
        ("pt", wt.POINT),
    ]


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, hotkey_id: int, callback):
        super().__init__()
        self._id = hotkey_id
        self._callback = callback

    def nativeEventFilter(self, event_type, message):  # noqa: N802
        try:
            if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                msg = ctypes.cast(int(message), ctypes.POINTER(_MSG)).contents
                if msg.message == WM_HOTKEY and int(msg.wParam) == self._id:
                    self._callback()
        except Exception:
            pass
        return False, 0


class GlobalHotkey(QObject):
    triggered = Signal()

    def __init__(self, combo: str = "ctrl+alt+e", parent: QObject | None = None):
        super().__init__(parent)
        self._combo = combo
        self._registered = False
        self._filter: _Filter | None = None

    def install(self) -> bool:
        parsed = parse_hotkey(self._combo)
        if parsed is None:
            return False
        mods, vk = parsed
        try:
            if not ctypes.windll.user32.RegisterHotKey(
                None, HOTKEY_ID, mods | MOD_NOREPEAT, vk
            ):
                return False
        except Exception:
            return False
        self._registered = True
        app = QCoreApplication.instance()
        if app is not None:
            self._filter = _Filter(HOTKEY_ID, self.triggered.emit)
            app.installNativeEventFilter(self._filter)
        return True

    def uninstall(self) -> None:
        if not self._registered:
            return
        try:
            ctypes.windll.user32.UnregisterHotKey(None, HOTKEY_ID)
        except Exception:
            pass
        app = QCoreApplication.instance()
        if app is not None and self._filter is not None:
            try:
                app.removeNativeEventFilter(self._filter)
            except Exception:
                pass
        self._registered = False
        self._filter = None

    def __del__(self):  # pragma: no cover
        try:
            self.uninstall()
        except Exception:
            pass
