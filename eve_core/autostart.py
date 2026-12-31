"""开机自启动（Windows 注册表 Run 项）。

写到 `HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run`，只对当前用户生效，
不需要管理员权限。值形如：

    "D:\\python\\pythonw.exe" "D:\\1\\EVE\\eve_gui.py" --background

用 `pythonw.exe` 启动：不会弹黑色控制台窗口；`--background` 让伊芙直接进后台
（只显示悬浮球，主窗口不弹出来）。
"""

from __future__ import annotations

import sys
import winreg
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "EVE"


def gui_root() -> Path:
    """项目根目录（eve_gui.py 所在处）。"""
    return Path(__file__).resolve().parents[1]


def _pythonw() -> str:
    """优先用 pythonw（无控制台）；没有就退回当前解释器。"""
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    if candidate.exists():
        return str(candidate)
    return str(exe)


def command(root: Path | None = None) -> str:
    """注册表里要写的命令行。"""
    base = Path(root) if root else gui_root()
    gui = base / "eve_gui.py"
    return f'"{_pythonw()}" "{gui}" --background'


def is_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _kind = winreg.QueryValueEx(key, VALUE_NAME)
        return bool(value)
    except FileNotFoundError:
        return False
    except OSError:
        return False


def enable(root: Path | None = None) -> str:
    """写入（或覆盖）自启动项，返回写入的命令。"""
    cmd = command(root)
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
    ) as key:
        winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, cmd)
    return cmd


def disable() -> bool:
    """删除自启动项；返回之前是否存在。"""
    existed = is_enabled()
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.DeleteValue(key, VALUE_NAME)
    except FileNotFoundError:
        pass
    except OSError:
        pass
    return existed


def toggle() -> bool:
    """开↔关；返回切换后的状态。"""
    if is_enabled():
        disable()
        return False
    enable()
    return True
