"""桌面操作工具。

设计原则（与 docs/design-mvp.md §11.6 一致）：
1. 优先用系统接口（窗口枚举/激活、程序启动），不确定就退到键鼠注入。
2. 视觉定位是最后手段——截图一次约 11 秒，只在该用时用。
3. 每个动作都可记录、可回放；高风险动作由档位的 require_confirm 兜底。

依赖：pyautogui（已装）、ctypes（标准库）、tkinter（标准库，用于中文粘贴）。
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import re
import threading
from pathlib import Path
import time
from typing import Any

from .registry import ToolRegistry, ToolSpec

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
WM_CLOSE = 0x0010

# 窗口标题里出现「snake.py -」「README.md -」这种，说明这个窗口里是某个文件的内容
_DOC_WINDOW = re.compile(r"[^\s]+\.[A-Za-z0-9]{1,6}\s*[-–—]")


def _pid_exe(pid: int) -> str:
    """取进程可执行文件全路径，失败返回空串。"""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return ""
    try:
        size = wt.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


# ---------- 窗口（纯 ctypes，不引三方库）----------

# 当前"在操作的窗口"。截图默认截它，而不是前台窗口——
# 否则 agent 自己跑在 EVE 窗口里时，截到的永远是聊天窗口（踩过好几次）。
_target = threading.local()


def set_target(hwnd: int, title: str = "") -> None:
    try:
        _target.hwnd = int(hwnd or 0)
        _target.title = title or ""
    except (TypeError, ValueError):
        _target.hwnd, _target.title = 0, ""


def get_target() -> tuple[int, str]:
    return getattr(_target, "hwnd", 0), getattr(_target, "title", "")


def clear_target() -> None:
    set_target(0, "")


def _enum_windows() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    proc_type = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        found.append({"hwnd": int(hwnd), "title": buf.value, "pid": int(pid.value)})
        return True

    user32.EnumWindows(proc_type(callback), 0)
    return found


def _match_windows(query: str) -> list[dict[str, Any]]:
    query = (query or "").strip().lower()
    windows = _enum_windows()
    if not query:
        return windows
    return [w for w in windows if query in w["title"].lower()]


def window_list(args: dict[str, Any]) -> str:
    windows = _match_windows(args.get("filter", ""))
    if not windows:
        return "[ok] 没有匹配的窗口。可以先不带 filter 调用一次看看全部窗口。"
    lines = [f"{w['hwnd']}\t{w['title']}" for w in windows[:30]]
    return "[ok] 可见窗口（hwnd\\t标题）：\n" + "\n".join(lines)


def _force_foreground(hwnd: int) -> bool:
    """Windows 默认禁止后台进程抢焦点，这里用 attach 线程的常规办法绕一下。

    **只在最小化时**才 ShowWindow(SW_RESTORE)。SW_RESTORE 的文档语义是
    "把最小化**或最大化**的窗口恢复成原始大小和位置"——对最大化窗口调用它，
    等于当场取消最大化（用户看到的就是"最大化的窗口忽然变成半屏"），
    而且窗口一动，之前记下的截图区域和控件坐标全偏了。
    """
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE：这里只用来还原最小化
        time.sleep(0.1)
    if user32.SetForegroundWindow(hwnd):
        return True

    fg = user32.GetForegroundWindow()
    fg_thread = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    target_thread = user32.GetWindowThreadProcessId(hwnd, None)
    if fg_thread and target_thread and fg_thread != target_thread:
        user32.AttachThreadInput(fg_thread, target_thread, True)
        user32.BringWindowToTop(hwnd)
        ok = bool(user32.SetForegroundWindow(hwnd))
        user32.AttachThreadInput(fg_thread, target_thread, False)
        if ok:
            return True
    return bool(user32.SetForegroundWindow(hwnd))


def window_identity(hwnd: int) -> str:
    """窗口的稳定身份：程序名 + 窗口类名。

    不能用标题——标题会随文件改名、未保存状态（"*"）变化，
    拿它当记忆的键，第二天就全对不上了。
    """
    try:
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = Path(_pid_exe(int(pid.value))).name.lower() if pid.value else ""
        buffer = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, buffer, 256)
        klass = buffer.value
        if not exe and not klass:
            return ""
        return f"{exe}|{klass}"
    except Exception:
        return ""


def window_exe_stamp(hwnd: int) -> float:
    """该窗口所属程序的 exe 修改时间。变了 = 软件更新过，旧坐标作废。"""
    try:
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return 0.0
        path = _pid_exe(int(pid.value))
        if not path or not Path(path).exists():
            return 0.0
        return float(os.path.getmtime(path))
    except Exception:
        return 0.0


def _window_state(hwnd: int) -> str:
    """给模型看的窗口状态。

    窗口是最大化/半屏/普通，直接决定"截图里的坐标还算不算数"——
    最大化时窗口铺满屏，普通状态下它只占一块，同一个控件位置差很远。
    """
    try:
        handle = ctypes.c_void_p(int(hwnd))
        if user32.IsIconic(handle):
            return "最小化"
        if user32.IsZoomed(handle):
            return "最大化"
        return "普通大小"
    except Exception:
        return "未知"


def window_focus(args: dict[str, Any]) -> str:
    hwnd = args.get("hwnd")
    title = str(args.get("title", "")).strip()

    if hwnd:
        target = int(hwnd)
    elif title:
        matches = _match_windows(title)
        if not matches:
            return f"[error] 没有标题包含 '{title}' 的窗口"
        target = matches[0]["hwnd"]
    else:
        return "[error] 需要 hwnd 或 title 之一"

    if not _force_foreground(target):
        return (
            "[error] 无法激活该窗口（系统拒绝前台切换）。"
            "可以让用户手动点一下，或用 key_hotkey('alt+tab') 换过去"
        )
    time.sleep(0.2)
    # 记住它：后面的截图要截这个窗口，而不是碰巧在前台的那个
    title_of = next((w["title"] for w in _enum_windows() if w["hwnd"] == target), title)
    set_target(target, title_of)
    return (
        f"[ok] 已激活 hwnd={target}（之后的截图默认截它，状态：{_window_state(target)}）"
    )


def window_close(args: dict[str, Any]) -> str:
    hwnd = args.get("hwnd")
    title = str(args.get("title", "")).strip()
    if hwnd:
        target = int(hwnd)
    elif title:
        matches = _match_windows(title)
        if not matches:
            return f"[error] 没有标题包含 '{title}' 的窗口"
        target = matches[0]["hwnd"]
    else:
        return "[error] 需要 hwnd 或 title 之一"

    if not user32.PostMessageW(target, WM_CLOSE, 0, 0):
        return f"[error] 无法向 hwnd={target} 发送关闭消息"
    time.sleep(0.35)
    if user32.IsWindow(target):
        return (
            f"[ok] 已向 hwnd={target} 发送关闭请求，但窗口仍在。"
            "多半弹出了「是否保存」对话框，需要用户处理"
        )
    current, _ = get_target()
    if current == target:
        clear_target()
    return f"[ok] 窗口 hwnd={target} 已关闭"


# ---------- 键鼠注入 ----------


def _require_pyautogui():
    import pyautogui

    pyautogui.FAILSAFE = True  # 鼠标甩到左上角即中止，保命
    pyautogui.PAUSE = 0.05
    return pyautogui


def _clipboard_get() -> str | None:
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    try:
        return root.clipboard_get()
    except Exception:
        return None
    finally:
        root.destroy()


def _clipboard_set(text: str) -> None:
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    root.clipboard_clear()
    root.clipboard_append(text)
    root.update()
    time.sleep(0.05)
    root.destroy()


def _foreground_title() -> str:
    try:
        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        return buffer.value or ""
    except Exception:
        return ""


def key_type(args: dict[str, Any]) -> str:
    """输入文本。

    一律走"剪贴板 + Ctrl+V"，不用 pyautogui.write。原因很实在：
    中文输入法处于激活状态时，合成按键会被 IME 吃掉——实测输入 "hello eve"
    变成了 "helloeve"，空格被当成选词键吞掉了。粘贴绕开整个 IME。
    代价是会临时占用剪贴板，所以前后各做一次保存/恢复。

    `save=true` 会在输入后补一次 Ctrl+S。实测本地模型经常输完就宣布"已保存"，
    可文件其实还是空的——这个开关让它一次调用就能真的落盘。
    """
    text = str(args.get("text", ""))
    if not text:
        return "[error] 缺少 text"

    gui = _require_pyautogui()
    saved = _clipboard_get()
    try:
        _clipboard_set(text)
        time.sleep(0.08)
        gui.hotkey("ctrl", "v")
        time.sleep(0.15)  # 等目标应用真正读完剪贴板
    finally:
        if saved is not None:
            try:
                _clipboard_set(saved)
            except Exception:
                pass

    want_save = bool(args.get("save", False))
    if want_save:
        time.sleep(0.2)
        gui.hotkey("ctrl", "s")
        time.sleep(0.4)
        return f"[ok] 已输入 {len(text)} 个字符，并按 ctrl+s 保存"

    title = _foreground_title()
    if _DOC_WINDOW.search(title):
        return (
            f"[ok] 已输入 {len(text)} 个字符。**还没保存**——"
            f"当前窗口 {title!r} 里是未落盘的内容，按 ctrl+s 才写进文件。"
        )
    return f"[ok] 已输入 {len(text)} 个字符"


def key_hotkey(args: dict[str, Any]) -> str:
    combo = str(args.get("keys", "")).strip().lower()
    if not combo:
        return "[error] 缺少 keys，例如 ctrl+s"
    parts = [p.strip() for p in combo.replace(" ", "").split("+") if p.strip()]
    if not parts:
        return "[error] keys 格式不对，例如 ctrl+s"
    gui = _require_pyautogui()
    gui.hotkey(*parts)
    return f"[ok] 已按下 {'+'.join(parts)}"


def mouse_click(args: dict[str, Any]) -> str:
    if args.get("x_frac") is not None or args.get("y_frac") is not None:
        return _click_by_fraction(args)

    try:
        x = int(args["x"])
        y = int(args["y"])
    except (KeyError, TypeError, ValueError):
        return "[error] 需要整数 x 和 y（或 x_frac 和 y_frac）"
    clicks = int(args.get("clicks", 1) or 1)
    if not (0 <= x <= 20000 and 0 <= y <= 20000):
        return f"[error] 坐标不合理：({x}, {y})"

    gui = _require_pyautogui()
    gui.click(x=x, y=y, clicks=max(1, min(clicks, 3)), interval=0.15)
    _remember_click(str(args.get("target") or ""), x, y)
    return f"[ok] 已点击 ({x}, {y}) x{clicks}"


def _click_by_fraction(args: dict[str, Any]) -> str:
    """按"窗口内比例"点击（0–1）。模型看的是缩小的截图，用比例就不怕缩放。"""
    try:
        fx = float(args.get("x_frac"))
        fy = float(args.get("y_frac"))
    except (TypeError, ValueError):
        return "[error] x_frac 和 y_frac 要一起给，范围 0–1"
    if not (0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0):
        return f"[error] 比例要落在 0–1：({fx}, {fy})"

    try:
        from eve_core import vision

        hwnd, _title = get_target()
        info = vision.window_info(int(hwnd or 0)) if hwnd else None
        if info is None:
            return ("[error] 当前没有目标窗口，算不了比例坐标；"
                    "先 window_focus / app_launch，或改用绝对坐标 x / y")
        left, top, right, bottom = info[1]
        x = int(left + fx * (right - left))
        y = int(top + fy * (bottom - top))
    except Exception as exc:
        return f"[error] 比例换算失败：{type(exc).__name__}: {exc}"

    clicks = int(args.get("clicks", 1) or 1)
    gui = _require_pyautogui()
    gui.click(x=x, y=y, clicks=max(1, min(clicks, 3)), interval=0.15)
    _remember_click(str(args.get("target") or ""), x, y)
    return f"[ok] 已点击 {fx:.2f},{fy:.2f} → ({x}, {y}) x{clicks}"


def _remember_click(target: str, x: int, y: int) -> None:
    """点了什么就记什么——这是主路径（截图→自己算坐标→点）唯一的学习入口。

    只记相对窗口的坐标；`target` 是模型自己给的标签（"文件传输助手"），
    没给标签就记不了：光有坐标，下次不知道它是点什么的。
    """
    label = (target or "").strip()
    if not label:
        return
    try:
        from eve_core import uimemory

        memory = uimemory.current()
        if memory is None:
            return
        from eve_core import vision

        current, _title = get_target()
        if not current:
            return
        info = vision.window_info(int(current))
        if info is None:
            return
        memory.remember(
            app=window_identity(int(current)),
            target=label,
            text=label,
            center=(x, y),
            window_rect=info[1],
            exe_stamp=window_exe_stamp(int(current)),
        )
    except Exception:
        pass


def register_desktop(registry: ToolRegistry) -> None:
    registry.register(
        ToolSpec(
            name="window_list",
            description="列出当前可见的窗口（hwnd 与标题）。在动手之前先用它确认目标窗口存在。",
            parameters={
                "type": "object",
                "properties": {
                    "filter": {"type": "string", "description": "标题包含的关键词，可留空"}
                },
            },
            handler=window_list,
            risk="low",
        )
    )
    registry.register(
        ToolSpec(
            name="window_focus",
            description="把指定窗口切到前台。优先用标题关键词匹配；hwnd 更精确。",
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "窗口标题关键词"},
                    "hwnd": {"type": "integer", "description": "窗口句柄（window_list 返回）"},
                },
            },
            handler=window_focus,
            risk="medium",
        )
    )
    registry.register(
        ToolSpec(
            name="window_close",
            description="关闭指定窗口（发送 WM_CLOSE）。窗口有未保存内容时会弹出系统对话框。",
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "窗口标题关键词"},
                    "hwnd": {"type": "integer", "description": "窗口句柄"},
                },
            },
            handler=window_close,
            risk="medium",
        )
    )
    registry.register(
        ToolSpec(
            name="key_type",
            description=(
                "向当前焦点窗口输入文本（中英文都支持，中文走剪贴板粘贴）。"
                "往编辑器里写文件时把 save 设成 true，会在输入后自动 ctrl+s 落盘。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "要输入的内容"},
                    "save": {
                        "type": "boolean",
                        "description": "输入后是否补一次 ctrl+s 保存，默认 false",
                    },
                },
                "required": ["text"],
            },
            handler=key_type,
            risk="medium",
        )
    )
    registry.register(
        ToolSpec(
            name="key_hotkey",
            description="按下组合键，例如 ctrl+s、alt+tab、win+r、enter。",
            parameters={
                "type": "object",
                "properties": {"keys": {"type": "string", "description": "用 + 连接，例如 ctrl+s"}},
                "required": ["keys"],
            },
            handler=key_hotkey,
            risk="medium",
        )
    )
    registry.register(
        ToolSpec(
            name="mouse_click",
            description=(
                "点击。**优先用 x_frac / y_frac**（0–1，相对当前窗口的宽高比例）："
                "模型看到的是缩小后的截图，用比例不需要换算，也不会因缩放点偏。"
                "已知绝对屏幕坐标时也可以用 x / y。"
                "点之前请填 target，说明你点的是什么（例如「文件传输助手」）——"
                "填了下次就能直接记住它的位置。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "x": {"type": "integer", "description": "屏幕绝对坐标（可选）"},
                    "y": {"type": "integer", "description": "屏幕绝对坐标（可选）"},
                    "x_frac": {"type": "number", "description": "相对当前窗口宽度的比例 0–1"},
                    "y_frac": {"type": "number", "description": "相对当前窗口高度的比例 0–1"},
                    "clicks": {"type": "integer", "description": "点击次数，默认 1"},
                    "target": {
                        "type": "string",
                        "description": "这次点的东西叫什么（可选，但填了能被记住）",
                    },
                },
                "required": [],
            },
            handler=mouse_click,
            risk="high",
        )
    )
