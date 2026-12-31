"""GUI 动作自动校验的测试：图像比较、OCR 兜底、包装器接线。

不截真实屏幕：用 PIL 合成前后图，OCR 用假函数注入，避免测试依赖桌面内容。
"""

import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw  # noqa: E402

import eve_agent.gui_verify as gv  # noqa: E402

CHECKS = []


def case(fn):
    CHECKS.append(fn)
    return fn


def _make_image(path: Path, color=(255, 255, 255), box=None) -> Path:
    image = Image.new("RGB", (400, 300), color)
    if box is not None:
        draw = ImageDraw.Draw(image)
        draw.rectangle(box, fill=(20, 20, 20))
    image.save(path)
    return path


@case
def identical_images_are_unchanged():
    with tempfile.TemporaryDirectory() as tmp:
        before = _make_image(Path(tmp) / "before.png")
        after = _make_image(Path(tmp) / "after.png")
        verdict, detail = gv.compare_images(
            before, after, ocr_reader=lambda path: ["一样的文字"]
        )
        assert verdict == "unchanged", (verdict, detail)
        assert "没有可见变化" in detail, detail


@case
def visible_pixel_change_is_detected():
    with tempfile.TemporaryDirectory() as tmp:
        before = _make_image(Path(tmp) / "before.png")
        after = _make_image(Path(tmp) / "after.png", box=(40, 40, 360, 260))
        verdict, detail = gv.compare_images(
            before, after, ocr_reader=lambda path: ["不应该用到 OCR"]
        )
        assert verdict == "changed_pixel", (verdict, detail)
        assert "画面有可见变化" in detail, detail


@case
def foreground_title_change_is_detected():
    with tempfile.TemporaryDirectory() as tmp:
        before = _make_image(Path(tmp) / "before.png")
        after = _make_image(Path(tmp) / "after.png")
        verdict, detail = gv.compare_images(
            before, after, before_title="无标题 - 记事本", after_title="readme.txt - 记事本"
        )
        assert verdict == "changed_title", (verdict, detail)
        assert "readme.txt" in detail, detail


@case
def ocr_catches_text_change_in_nearly_identical_pixels():
    with tempfile.TemporaryDirectory() as tmp:
        before = _make_image(Path(tmp) / "before.png")
        after = _make_image(Path(tmp) / "after.png")
        # 像素完全一样，假装 OCR 读出不同文字——真实场景是只改了一个字符
        verdict, detail = gv.compare_images(
            before, after, ocr_reader=lambda path: ["确定"] if path.name == "before.png" else ["取消"]
        )
        assert verdict == "changed_text", (verdict, detail)
        assert "取消" in detail and "确定" in detail, detail


@case
def ocr_failure_never_claims_success():
    with tempfile.TemporaryDirectory() as tmp:
        before = _make_image(Path(tmp) / "before.png")
        after = _make_image(Path(tmp) / "after.png")

        def broken(path):
            raise RuntimeError("OCR 不可用")

        verdict, detail = gv.compare_images(before, after, ocr_reader=broken)
        assert verdict == "unknown", (verdict, detail)
        assert "无法确认" in detail, detail


@case
def wrapper_appends_note_and_does_not_verify_errors():
    original_begin = gv.begin_verify
    original_finish = gv.finish_verify
    original_cleanup = gv.cleanup_verify
    try:
        events = []
        gv.begin_verify = lambda name: events.append(("begin", name)) or object()
        gv.finish_verify = lambda ctx, name: events.append(("finish", name)) or "【自动校验】✓ 画面变了"
        gv.cleanup_verify = lambda ctx: events.append(("cleanup",))

        def clicked(args):
            events.append(("action", tuple(sorted(args))))
            return "[ok] 已点击 (10, 20) x1"

        wrapped = gv.wrap_handler("mouse_click", clicked)
        output = wrapped({"x": 10, "y": 20})
        assert output == "[ok] 已点击 (10, 20) x1\n【自动校验】✓ 画面变了", output
        assert events[0] == ("begin", "mouse_click") and events[1][0] == "action", events
        assert ("finish", "mouse_click") in events, events

        events.clear()

        def refused(args):
            events.append(("action",))
            return "[error] 坐标不合理"

        output = gv.wrap_handler("mouse_click", refused)({})
        assert output == "[error] 坐标不合理"
        assert ("finish", "mouse_click") not in events, events
        assert ("cleanup",) in events, events
    finally:
        gv.begin_verify = original_begin
        gv.finish_verify = original_finish
        gv.cleanup_verify = original_cleanup


@case
def installing_can_be_disabled_and_is_idempotent_per_registry():
    from eve_agent.tools.registry import ToolRegistry, ToolSpec

    def build_registry():
        registry = ToolRegistry()
        registry.register(
            ToolSpec(
                name="mouse_click",
                description="test",
                parameters={"type": "object", "properties": {}},
                handler=lambda args: "[ok]",
                risk="low",
            )
        )
        return registry

    off = build_registry()
    original = off.spec("mouse_click").handler
    gv.install_gui_verification(off, SimpleNamespace(verify_gui_actions=False))
    assert off.spec("mouse_click").handler is original, "关闭时不应包装"

    on = build_registry()
    gv.install_gui_verification(on, SimpleNamespace(verify_gui_actions=True))
    wrapped = on.spec("mouse_click").handler
    assert wrapped is not original and getattr(wrapped, "__name__", "") == "<lambda>"


@case
def missing_before_snapshot_gives_a_caution_not_a_fake_success():
    note = gv.finish_verify(None, "mouse_click")
    assert "没能截到动作前画面" in note and "没有自动确认" in note, note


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
