"""OCR 模块的测试：文字匹配、去重合并、不可用时的降级。

不依赖网络；Windows OCR 不可用时相关用例自动跳过（打印 skip）。
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eve_core import ocr

CHECKS = []


def case(fn):
    CHECKS.append(fn)
    return fn


def box(text, cx, cy):
    return {"text": text, "box": (cx - 10, cy - 5, cx + 10, cy + 5), "cx": cx, "cy": cy}


@case
def exact_match_wins_over_partial():
    boxes = [box("下载", 100, 50), box("播放全部", 400, 270), box("播放", 700, 900)]
    hits = ocr.find_text(boxes, "播放全部")
    assert hits and hits[0]["text"] == "播放全部", hits


@case
def partial_character_overlap_is_accepted():
    """OCR 常把小字认糊（"播客"→"间播客"），允许按字重叠匹配。"""
    boxes = [box("间播客", 100, 300), box("我喜欢的音乐", 100, 500)]
    hits = ocr.find_text(boxes, "播客")
    assert hits and hits[0]["text"] == "间播客", hits


@case
def unrelated_text_is_filtered_out():
    boxes = [box("下载", 100, 50), box("最近播放", 100, 600)]
    assert ocr.find_text(boxes, "音量图标") == []


@case
def merge_drops_duplicates_from_the_two_passes():
    first = [box("播放全部", 400, 270), box("下载", 580, 270)]
    second = [box("播放全部", 401, 271), box("推荐", 110, 160)]
    merged = ocr._merge(first, second)
    texts = [item["text"] for item in merged]
    assert texts.count("播放全部") == 1, texts
    assert "推荐" in texts and "下载" in texts, texts


@case
def merge_caps_the_number_of_boxes():
    many = [box(f"行{i}", 10 * i, 10 * i) for i in range(200)]
    assert len(ocr._merge(many, [])) <= ocr.MAX_BOXES


@case
def missing_engine_returns_empty_not_crash():
    original = ocr.available
    ocr.available = lambda: False
    try:
        assert ocr.read_boxes(Path("nope.png")) == []
    finally:
        ocr.available = original


@case
def real_ocr_reads_a_rendered_label():
    """真跑一次系统 OCR：画一张带大字的图，看能不能读出来。"""
    if not ocr.available():
        print("     （本机没有 winsdk，跳过）")
        return
    from PIL import Image, ImageDraw

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "label.png"
        image = Image.new("RGB", (600, 160), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle([40, 40, 300, 120], fill=(230, 70, 70))
        draw.text((70, 65), "PLAY ALL", fill="white")
        image.save(path)

        boxes = ocr.read_boxes(path, enhanced=False)
        assert boxes, "OCR 一行都没读出来"
        text = " ".join(item["text"] for item in boxes).upper()
        assert "PLAY" in text or "ALL" in text, text


# ---------------------------------------------------------------------------
# 候选打分：Windows OCR 没有置信度，只能靠"文字吻合 + 几何合理"自己算
# ---------------------------------------------------------------------------


def wide_box(text, x, y, width=620, height=22):
    """一行正文：又宽又扁，不该被当成控件。"""
    return {"text": text, "box": (x, y, x + width, y + height),
            "cx": x + width // 2, "cy": y + height // 2}


@case
def rank_prefers_short_label_over_paragraph():
    boxes = [
        wide_box("我打算建两个子文件夹，把图片和文档分别挪进去", 100, 300),
        box("动手吧", 900, 500),
    ]
    hits = ocr.rank(boxes, "动手吧")
    assert hits[0]["text"] == "动手吧", hits
    assert hits[0]["score"] >= 3.0, hits[0]["score"]
    assert ocr.is_decisive(hits), "明显更优时不该再花一次模型调用"


@case
def rank_scores_are_sorted_and_capped():
    boxes = [box(f"按钮{i}", 40 * i, 100) for i in range(20)]
    hits = ocr.rank(boxes, "按钮")
    assert len(hits) <= ocr.MAX_CANDIDATES
    scores = [h["score"] for h in hits]
    assert scores == sorted(scores, reverse=True), scores


@case
def dedupe_merges_same_line_with_different_text():
    """OCR 两遍常给出长度不同的同一行（"HelloTarget" / "Hello Target XYZ"）。"""
    first = {"text": "HelloTarget", "box": (100, 200, 240, 220), "cx": 170, "cy": 210}
    second = {"text": "Hello Target XYZ", "box": (100, 199, 380, 221), "cx": 240, "cy": 210}
    merged = ocr._dedupe([first, second])
    assert len(merged) == 1, merged
    assert merged[0]["text"] == "Hello Target XYZ", "合并时应保留文字更完整的那条"


@case
def dedupe_keeps_different_lines():
    a = {"text": "确定", "box": (100, 200, 160, 220), "cx": 130, "cy": 210}
    b = {"text": "确定", "box": (100, 400, 160, 420), "cx": 130, "cy": 410}
    assert len(ocr._dedupe([a, b])) == 2


@case
def identical_texts_are_not_ambiguous():
    a = box("发送", 100, 300)
    b = box("发送", 700, 300)
    hits = ocr.rank([a, b], "发送")
    assert ocr.is_decisive(hits), "同一句话出现两次，语义上没有歧义"


@case
def two_plausible_targets_are_not_decisive():
    hits = [{"text": "保存", "score": 2.6, "box": (0, 0, 40, 20), "cx": 20, "cy": 10},
            {"text": "保存并关闭", "score": 2.4, "box": (0, 40, 90, 60), "cx": 45, "cy": 50}]
    assert not ocr.is_decisive(hits), "两个都说得通时应该让模型选"


@case
def same_image_is_read_once():
    """同一张图第二次要走缓存：OCR 是 100ms 级，缓存是 0.3ms 级。"""
    if not ocr.available():
        print("     （本机没有 winsdk，跳过）")
        return
    from PIL import Image, ImageDraw

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "cache.png"
        image = Image.new("RGB", (360, 120), "white")
        ImageDraw.Draw(image).text((30, 40), "CACHE TEST", fill="black")
        image.save(path)

        ocr.clear_cache()
        first = ocr.read_boxes(path, enhanced=False)
        assert ocr._CACHE, "第一次读应该写进缓存"
        second = ocr.read_boxes(path, enhanced=False)
        assert [b["text"] for b in first] == [b["text"] for b in second]

        # 内容变了（另存一份改了像素）就必须重新读，不能拿旧缓存
        image2 = Image.new("RGB", (360, 120), "white")
        ImageDraw.Draw(image2).text((30, 40), "OTHER", fill="black")
        changed = Path(tmp) / "cache2.png"
        image2.save(changed)
        ocr.read_boxes(changed, enhanced=False)
        assert len(ocr._CACHE) >= 2, "不同内容应该是两个缓存项"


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
    print(f"\n{len(CHECKS) - failed}/{len(CHECKS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
