"""GUI 动作后的自动校验：点完 / 输完 / 按完快捷键，先自己看一眼画面有没有变。

以前每次操作后都要模型再调一次 `screen_read` 才能确认；小模型经常点完就宣布
"已经打开了"，即使界面毫无反应。这里在工具执行前后各截一张**目标窗口**
（没有目标窗口时截前台窗口；不截全屏，避免别的窗口里的视频/日志/时钟动一下就被误判）：

- 前台窗口标题变了 → 有效变化；
- 像素差异明显 → 有效变化；
- 差异很小 → 再用 OCR 比文字，抓单个字符输入这种细微变化；
- 没有变化 → 明确告诉模型"没看到变化"，别直接认定成功。

只做观察与报告，**不重试动作本身**——点错地方的重试策略仍由模型决定，避免在
密码框、删除按钮这类地方擅自多点一次。校验失败 / 截图失败永远不改变动作结果，
只追加一条提示。
"""

from __future__ import annotations

import shutil
import tempfile
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

# 真正改变界面的输入类动作。浏览器动作有自己的 CDP 返回值，不在这里重复截屏
VERIFY_TOOLS = ("mouse_click", "key_type", "key_hotkey")

SETTLE_SECONDS = 0.45       # 动作完成后给界面一点时间反应
PIXEL_CHANGE_RATIO = 0.015  # 超过 1.5% 像素明显变化，视为有变化
PIXEL_MEAN_DELTA = 2.0      # 或整体平均灰度差 >= 2
OCR_MAX_TEXTS = 3           # 报告里最多列几条 OCR 差异

OcrReader = Callable[[Path], list[str]]


@dataclass
class VerifyContext:
    action: str
    root: Path
    before: Path
    before_title: str = ""
    before_foreground: str = ""


def _capture_window(path: Path) -> tuple[str, str]:
    """截当前目标窗口，返回 (被截窗口标题, 当前前台窗口标题)。"""
    from eve_core import vision

    hwnd = 0
    try:
        from .tools import desktop

        hwnd = int(desktop.get_target()[0] or 0)
    except Exception:
        hwnd = 0
    shot = vision.capture(path=path, hwnd=hwnd)
    return str(getattr(shot, "window", "") or ""), _foreground_title()


def _foreground_title() -> str:
    try:
        from eve_core import vision

        found = vision.foreground_window()
        return str(found[1] or "") if found else ""
    except Exception:
        return ""


def begin_verify(action: str) -> VerifyContext | None:
    """动作执行前截一张全屏。返回 None 表示没截到（不影响动作继续执行）。"""
    root: Path | None = None
    try:
        root = Path(tempfile.mkdtemp(prefix="eve-verify-"))
        before = root / "before.png"
        window_title, foreground_title = _capture_window(before)
        return VerifyContext(
            action=action,
            root=root,
            before=before,
            before_title=window_title,
            before_foreground=foreground_title,
        )
    except Exception:
        if root is not None:
            shutil.rmtree(root, ignore_errors=True)
        return None


def cleanup_verify(ctx: VerifyContext | None) -> None:
    if ctx is not None:
        shutil.rmtree(ctx.root, ignore_errors=True)


def _pixel_stats(before: Path, after: Path) -> tuple[float, float]:
    """缩小到 360 宽后比较。返回 (明显变化像素比例, 平均灰度差 0–255)。"""
    from PIL import Image, ImageChops

    first = Image.open(before).convert("RGB")
    second = Image.open(after).convert("RGB")
    if first.size != second.size:
        return 1.0, 255.0
    width = 360
    if first.width > width:
        height = max(1, int(first.height * width / first.width))
        first = first.resize((width, height), Image.Resampling.BILINEAR)
        second = second.resize((width, height), Image.Resampling.BILINEAR)
    diff = ImageChops.difference(first, second).convert("L")
    hist = diff.histogram()
    total = max(1, first.width * first.height)
    changed = sum(hist[17:]) / total
    mean = sum(index * count for index, count in enumerate(hist)) / total
    return changed, mean


def _ocr_texts(path: Path) -> list[str]:
    from eve_core import ocr

    boxes = ocr.read_boxes(path, enhanced=True)
    texts: list[str] = []
    for box in boxes:
        text = " ".join(str(box.get("text") or "").split())
        if text:
            texts.append(text)
    return texts


def compare_images(
    before: Path,
    after: Path,
    *,
    before_title: str = "",
    after_title: str = "",
    ocr_reader: OcrReader | None = None,
) -> tuple[str, str]:
    """纯比较逻辑（不截屏、不等待），返回 (verdict, 中文说明)。"""
    if before_title and after_title and before_title != after_title:
        return (
            "changed_title",
            f"前台窗口标题变了：{before_title!r} → {after_title!r}",
        )

    changed, mean = _pixel_stats(before, after)
    if changed >= PIXEL_CHANGE_RATIO or mean >= PIXEL_MEAN_DELTA:
        return (
            "changed_pixel",
            f"画面有可见变化（像素差异 {changed:.1%}，平均灰度差 {mean:.1f}）",
        )

    reader = ocr_reader or _ocr_texts
    try:
        wanted_before = Counter(reader(before))
        wanted_after = Counter(reader(after))
    except Exception:
        if changed > 0.0002 or mean > 0.05:
            return (
                "unknown",
                "画面有细微像素变化，但 OCR 不可用，无法判断是否生效；"
                "需要时请 screen_read 确认",
            )
        return "unknown", "截图差异太小且 OCR 不可用，无法确认是否生效；需要时请 screen_read"

    added = list((wanted_after - wanted_before).elements())[:OCR_MAX_TEXTS]
    removed = list((wanted_before - wanted_after).elements())[:OCR_MAX_TEXTS]
    if added or removed:
        bits: list[str] = []
        if added:
            bits.append("新增/变为 " + "、".join(repr(text) for text in added))
        if removed:
            bits.append("消失/原为 " + "、".join(repr(text) for text in removed))
        return "changed_text", "OCR 识别到文字变化：" + "；".join(bits)

    return (
        "unchanged",
        f"画面在 {SETTLE_SECONDS:.2f} 秒内没有可见变化"
        f"（像素差异 {changed:.2%}，OCR 文字相同）。可能没点中、操作没生效，"
        "或界面还在加载；别直接认定成功，需要时稍等后 screen_read 或换候选点",
    )


def _format(verdict: str, detail: str) -> str:
    if verdict == "unchanged":
        return "【自动校验】⚠ " + detail
    if verdict == "unknown":
        return "【自动校验】？" + detail
    return "【自动校验】✓ " + detail + "。动作可能已生效，按计划继续并核对是否为你期望的结果"


def finish_verify(ctx: VerifyContext | None, action: str) -> str:
    """动作执行后等界面稳定、截图比较，返回追加给模型的说明。"""
    if ctx is None:
        return "【自动校验】？没能截到动作前画面，本次没有自动确认效果；需要时请 screen_read"

    try:
        time.sleep(SETTLE_SECONDS)
        after = ctx.root / "after.png"
        title_after, foreground_after = _capture_window(after)
        if (
            ctx.before_foreground
            and foreground_after
            and ctx.before_foreground != foreground_after
        ):
            # 快捷键 / 点击有时会弹出新窗口：目标窗口没变，但前台窗口换了也算变化
            verdict, detail = (
                "changed_title",
                f"前台窗口变了：{ctx.before_foreground!r} → {foreground_after!r}",
            )
        else:
            verdict, detail = compare_images(
                ctx.before,
                after,
                before_title=ctx.before_title,
                after_title=title_after,
            )
        return _format(verdict, detail)
    except Exception as exc:
        return (
            f"【自动校验】？校验截图失败（{type(exc).__name__}），本次没有自动确认；"
            "动作结果仍以上面的 [ok] 为准，需要时请 screen_read"
        )
    finally:
        cleanup_verify(ctx)


def wrap_handler(name: str, handler, cfg=None):
    """给动作工具套一层校验；cfg 关闭时原样返回，不产生任何额外开销。"""

    def wrapped(args):
        ctx = begin_verify(name)
        result = handler(args)
        if isinstance(result, str) and result.startswith(("[error]", "[denied]")):
            cleanup_verify(ctx)
            return result
        if not isinstance(result, str):
            result = str(result)
        try:
            note = finish_verify(ctx, name)
        except Exception:
            cleanup_verify(ctx)
            note = "【自动校验】？校验过程出错，本次没有自动确认；需要时请 screen_read"
        return f"{result}\n{note}"

    wrapped.__name__ = getattr(handler, "__name__", "gui_action")
    return wrapped


def install_gui_verification(registry, cfg=None) -> None:
    """在注册表里给鼠标 / 输入 / 快捷键工具套上自动校验。"""
    if cfg is None or not bool(getattr(cfg, "verify_gui_actions", True)):
        return
    for name in VERIFY_TOOLS:
        if not registry.has(name):
            continue
        spec = registry.spec(name)
        spec.handler = wrap_handler(name, spec.handler, cfg)
