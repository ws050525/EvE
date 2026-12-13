"""Windows 自带 OCR：把截图里的文字连位置一起读出来。

为什么需要它：色块检测只能抓"饱和色实心按钮"，纯文字控件、透明按钮、和背景同色
的按钮全都抓不到。但**文字**几乎人人都有，而且 OCR 给的是逐行 bbox，精度 10–15px。

用的是系统自带的 Windows.Media.Ocr（中文系统自带 zh-Hans 引擎），不下载模型、
不装外部程序，一次 200–300ms。

一个坑：低对比度的小字（半透明面板上的灰字）原图认不出来。
所以跑两遍——原图一遍、放大 2 倍加对比度一遍——结果合并去重。
实测这两遍是互补的：原图认出「播放全部」，增强图认出「推荐」。
"""

from __future__ import annotations

import asyncio
from pathlib import Path

MAX_BOXES = 60
OCR_TIMEOUT = 12.0   # 单次 OCR 硬上限：WinRT 的异步有时不回调，不设上限会永久挂住

# 同一张截图只跑一次 OCR。
# 关键在"同一张"：ui_find / screen_read 经常对没变化的界面连着调用，
# 每多跑一遍就是 50–340ms 白烧；而打分只要 0.2ms，缓存省的是 OCR 本身。
_CACHE: dict[str, list[dict]] = {}
_CACHE_LIMIT = 6


def available() -> bool:
    try:
        import winsdk  # noqa: F401
    except Exception:
        return False
    return True


def _engine():
    from winsdk.windows.globalization import Language
    from winsdk.windows.media.ocr import OcrEngine

    engine = None
    for tag in ("zh-Hans", "zh-Hans-CN", "en-US"):
        try:
            engine = OcrEngine.try_create_from_language(Language(tag))
        except Exception:
            engine = None
        if engine is not None:
            break
    if engine is None:
        engine = OcrEngine.try_create_from_user_profile_languages()
    return engine


async def _recognize(path: Path, scale: float = 1.0):
    from winsdk.windows.graphics.imaging import BitmapDecoder
    from winsdk.windows.storage import FileAccessMode, StorageFile

    engine = _engine()
    if engine is None:
        return []
    file = await StorageFile.get_file_from_path_async(str(path))
    stream = await file.open_async(FileAccessMode.READ)
    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()
    result = await engine.recognize_async(bitmap)

    boxes = []
    for line in result.lines:
        words = line.words
        if not words:
            continue
        text = "".join(word.text for word in words).strip()
        if not text:
            continue
        left = min(word.bounding_rect.x for word in words) / scale
        top = min(word.bounding_rect.y for word in words) / scale
        right = max(word.bounding_rect.x + word.bounding_rect.width for word in words) / scale
        bottom = max(word.bounding_rect.y + word.bounding_rect.height for word in words) / scale
        boxes.append(
            {
                "text": text,
                "box": (int(left), int(top), int(right), int(bottom)),
                "cx": int((left + right) / 2),
                "cy": int((top + bottom) / 2),
            }
        )
    return boxes


def _enhanced_copy(path: Path, folder: Path | None = None) -> Path | None:
    try:
        from PIL import Image, ImageEnhance

        image = Image.open(path).convert("L")
        image = image.resize((image.width * 2, image.height * 2), Image.LANCZOS)
        image = ImageEnhance.Contrast(image).enhance(1.8)
        target = ((folder or Path(".tmp") / "vision") / "ocr-enhanced.png").resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        image.save(target)
        return target
    except Exception:
        return None


def _watchdog(fn, timeout: float = OCR_TIMEOUT, fallback=None):
    """在子线程里跑 fn，超过 timeout 就放弃。

    WinRT 的 `recognize_async` 偶尔不回调（尤其在已经跑着截图/流式请求的进程里），
    `asyncio.run` 会一直等下去——整个 ui_find 就冻住了（实测冻过 10 分钟）。
    线程杀不掉，但我们可以不等它：返回空结果，让上层降级。
    """
    import threading

    box: dict = {}

    def run() -> None:
        try:
            box["value"] = fn()
        except Exception as exc:
            box["error"] = exc

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        return fallback
    if "error" in box:
        raise box["error"]
    return box.get("value", fallback)


def _run(coro):
    try:
        return asyncio.run(coro)
    except RuntimeError:
        # 已经有事件循环在跑（少见）：开个新线程跑完再回
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()


def _merge(first: list[dict], second: list[dict]) -> list[dict]:
    """按文字内容 + 位置去重：同一行在两个版本里都会出现。"""
    seen = set()
    merged = []
    for item in first + second:
        key = (item["text"].replace(" ", ""), item["cx"] // 12, item["cy"] // 12)
        if key in seen:
            continue
        seen.add(key)
        merged.append(item)
    return merged[:MAX_BOXES]


def _content_key(path: Path, enhanced: bool) -> str | None:
    """按图片内容做键：路径每次截图都不同，内容相同才算同一张。"""
    try:
        import hashlib

        digest = hashlib.blake2b(digest_size=16)
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(256 * 1024), b""):
                digest.update(chunk)
        return f"{digest.hexdigest()}:{int(enhanced)}"
    except Exception:
        return None


def read_boxes(path: Path, enhanced: bool = True) -> list[dict]:
    """读出图里所有文字行及位置。不可用时返回空列表（调用方自己降级）。

    同一张图（内容一致）会走缓存——见 `_CACHE` 的注释。
    """
    key = _content_key(Path(path), enhanced)
    if key is not None and key in _CACHE:
        return [dict(item) for item in _CACHE[key]]
    boxes = _read_boxes_uncached(Path(path), enhanced)
    if key is not None:
        if len(_CACHE) >= _CACHE_LIMIT:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = [dict(item) for item in boxes]
    return boxes


_REGION_CACHE: dict[str, list[dict]] = {}


def read_boxes_region(path: Path, rect: tuple[int, int, int, int]) -> list[dict]:
    """只认图里的一块区域（坐标是图片像素）。

    验证"记忆里的位置还对不对"用这个：裁 100×40 的一小块去 OCR，
    比整屏 OCR 快一个数量级，够判断那个文字还在不在。
    """
    if not available():
        return []
    left, top, right, bottom = [int(v) for v in rect]
    if right - left < 4 or bottom - top < 4:
        return []
    key = f"{_content_key(Path(path), False)}:{left},{top},{right},{bottom}"
    if key in _REGION_CACHE:
        return [dict(item) for item in _REGION_CACHE[key]]
    try:
        from PIL import Image
    except ImportError:
        return []
    try:
        image = Image.open(path).crop((left, top, right, bottom))
        target = (Path(".tmp") / "vision" / "ocr-region.png").resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        image.save(target)
        boxes = _watchdog(
            lambda: _read_boxes_uncached(target, enhanced=False),
            OCR_TIMEOUT, fallback=[],
        ) or []
    except Exception:
        return []
    shifted = [
        {
            "text": b["text"],
            "box": (b["box"][0] + left, b["box"][1] + top, b["box"][2] + left, b["box"][3] + top),
            "cx": b["cx"] + left,
            "cy": b["cy"] + top,
        }
        for b in boxes
    ]
    if len(_REGION_CACHE) >= 32:
        _REGION_CACHE.pop(next(iter(_REGION_CACHE)))
    _REGION_CACHE[key] = [dict(b) for b in shifted]
    return shifted


def clear_cache() -> None:
    _CACHE.clear()
    _REGION_CACHE.clear()


def _read_boxes_uncached(path: Path, enhanced: bool = True) -> list[dict]:
    if not available():
        return []
    path = path.resolve()  # Windows 的 StorageFile 不认相对路径（WinError -2147024809）
    try:
        boxes = _watchdog(lambda: _run(_recognize(path)), OCR_TIMEOUT, fallback=[]) or []
    except Exception:
        return []
    if enhanced:
        prepared = _enhanced_copy(path)
        if prepared is not None:
            try:
                extra = _watchdog(
                    lambda: _run(_recognize(prepared, scale=2.0)),
                    OCR_TIMEOUT, fallback=[],
                )
                if extra:
                    boxes = _merge(boxes, extra or [])
            except Exception:
                pass
    return [b for b in boxes if b["text"]]


def find_text(boxes: list[dict], target: str) -> list[dict]:
    """按关键词粗筛：目标里的字有多少落在这一行里。"""
    target = (target or "").strip()
    if not target:
        return []
    chars = [c for c in target if not c.isspace()]
    scored = []
    for item in boxes:
        text = item["text"].replace(" ", "")
        if target in text:
            scored.append((len(target), item))
            continue
        hit = sum(1 for c in set(chars) if c in text)
        if hit and hit / len(set(chars)) >= 0.6:
            scored.append((hit, item))
    scored.sort(key=lambda pair: -pair[0])
    return [item for _score, item in scored]


# ---------------------------------------------------------------------------
# 候选打分：OCR 没有置信度，就用"文字吻合度 + 控件几何"自己算一个权重
# ---------------------------------------------------------------------------
#
# Windows.Media.Ocr 只给 text 和 bounding_rect，**没有 confidence**（实测确认）。
# 所以"按 OCR 权重过滤"只能换成两件能算的事：
#   1. 文字吻合度：完全相等 > 目标被包含（越短越像控件）> 字符覆盖率
#   2. 几何合理性：一个可点标签通常 12–48px 高、宽度不超过高度的几倍；
#      又宽又扁的多半是段落，点它没意义
# 这两条加起来就能把"整段话里恰好有几个字对得上"的假阳性压掉。

MAX_CANDIDATES = 6
MIN_SCORE = 0.9


def _norm(text: str) -> str:
    """去空格，全角标点归一：OCR 会把「，」认成「．」或「，」，比较时别较真。"""
    table = str.maketrans("，。：；！？（）【】「」", ",.:;!?()[]()")
    return (text or "").translate(table).replace(" ", "").strip()


def _geometry_ok(item: dict) -> bool:
    left, top, right, bottom = item["box"]
    width, height = right - left, bottom - top
    if height < 8 or height > 72:
        return False
    if width < 6:
        return False
    # 又宽又扁 = 一行正文，不是控件
    if width > height * 8 + 120:
        return False
    return True


def score(item: dict, target: str) -> float:
    """给一条 OCR 结果打分。0 表示不相关。"""
    text = _norm(item.get("text", ""))
    want = _norm(target)
    if not text or not want:
        return 0.0

    if text == want:
        base = 4.0
    elif want in text:
        # 被包住：越接近整行越像控件标签，越长越可能是一段话
        ratio = len(want) / max(1, len(text))
        base = 2.2 + 1.4 * ratio
    else:
        chars = set(want)
        cover = sum(1 for c in chars if c in text) / max(1, len(chars))
        if cover < 0.6:
            return 0.0
        base = 0.6 + 1.4 * cover

    if _geometry_ok(item):
        base += 0.35          # 尺寸像控件，加一点
    else:
        base *= 0.4           # 尺寸不像控件（段落/状态栏小字），大幅折价
    return base


def _iou(a: tuple, b: tuple) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    left, top = max(ax1, bx1), max(ay1, by1)
    right, bottom = min(ax2, bx2), min(ay2, by2)
    if right <= left or bottom <= top:
        return 0.0
    inter = (right - left) * (bottom - top)
    area_a = max(1, (ax2 - ax1) * (ay2 - ay1))
    area_b = max(1, (bx2 - bx1) * (by2 - by1))
    return inter / (area_a + area_b - inter)


def _dedupe(items: list[dict]) -> list[dict]:
    """同一行被两次 OCR 认出来时，位置差一两像素、标点也可能不同。

    判重不能只看文字相等（"输入“" vs "输入，，，"；句末"。"/"。"），
    要看**框是否几乎重合**：同一物理行的 IoU 通常 > 0.8，
    不同行几乎不可能重合。重合时留文字更完整的那条。
    """
    kept: list[dict] = []
    for item in items:
        duplicate = False
        for index, other in enumerate(kept):
            if _same_line(item["box"], other["box"]):
                if len(item.get("text", "")) > len(other.get("text", "")):
                    kept[index] = item
                duplicate = True
                break
        if not duplicate:
            kept.append(item)
    return kept


def _same_line(a: tuple, b: tuple) -> bool:
    """两个框是不是同一条文字行。

    OCR 两遍经常给出长度不同的结果（"HelloTarget" vs "Hello Target XYZ"），
    IoU 可能只有 0.5，但它们在**同一行、彼此包含**——按重叠比例判更稳。
    """
    if _iou(a, b) >= 0.5:
        return True
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    v_overlap = min(ay2, by2) - max(ay1, by1)
    h_overlap = min(ax2, bx2) - max(ax1, bx1)
    if v_overlap <= 0 or h_overlap <= 0:
        return False
    min_h = max(1, min(ay2 - ay1, by2 - by1))
    min_w = max(1, min(ax2 - ax1, bx2 - bx1))
    return v_overlap / min_h >= 0.7 and h_overlap / min_w >= 0.6


def rank(boxes: list[dict], target: str, limit: int = MAX_CANDIDATES) -> list[dict]:
    """按匹配度排序的候选，附带 score 字段。

    和 find_text 的区别：会丢掉几何不合理的段落、去掉重复行、
    并且**保留分数**——调用方可以据此判断"第一个是不是明显更靠谱"，
    靠谱就不用再多花一次模型调用去选。
    """
    scored: list[dict] = []
    for item in _dedupe(list(boxes or [])):
        value = score(item, target)
        if value < MIN_SCORE:
            continue
        scored.append({**item, "score": round(value, 2)})
    scored.sort(key=lambda it: (-it["score"], it["box"][1], it["box"][0]))
    return scored[:limit]


def is_decisive(hits: list[dict], ratio: float = 1.35) -> bool:
    """第一条是不是明显优于第二条——是的话就别再花一次模型调用来选了。

    判断依据有三条，满足任一即可：
    1. 只有一条候选；
    2. 前两条**文字相同或互相包含**（重复的同一句话，语义上没有歧义）；
    3. 第一条分数够高，且比第二条高出一个身位。
    """
    if not hits:
        return False
    if len(hits) == 1:
        return True
    first = _norm(hits[0].get("text", ""))
    second = _norm(hits[1].get("text", ""))
    if first and second:
        # 只把"几乎同一句话"当重复：「保存」和「保存并关闭」是两个不同按钮，
        # 长度差太多就不能替模型拍板
        shorter, longer = sorted((first, second), key=len)
        same_line = shorter == longer or (
            shorter in longer and len(longer) <= len(shorter) * 1.4
        )
        if same_line:
            return True
    top, other = hits[0]["score"], hits[1]["score"]
    return top >= 2.4 and top >= other * ratio
