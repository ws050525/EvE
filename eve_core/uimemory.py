"""界面的长期记忆：记住"这个软件的这个按钮，在这个位置"。

人类的做法：第一次开某个软件要四处找，找到一次之后，下次眼睛直接落在那儿。
伊芙之前每次都从零开始——截图、OCR、排序、猜。这里补上"找过一次就记住"。

和 `eve_agent/macros.py` 的区别：
- 宏记的是**任务**（"搜索并播放"这一整套动作），由用户意图触发；
- 这里记的是**控件位置**（"记事本的「文件」在左上角 2%、3%"），由 `ui_find` 触发。

三条设计原则（宁可记错也不要乱点）：

1. **只记相对坐标**：存的是相对窗口矩形的比例。窗口最大化/移动/改尺寸之后，
   相对位置不变，绝对坐标必然失效（这个坑 v0.39.1 刚踩过）。
2. **每次用之前先验证**：按记忆位置裁一小块图做 OCR，确认那个文字还在那儿。
   对得上才点；对不上就当没记住，回到正常流程，并给这条记忆记一次 miss。
3. **会过期**：连续 miss 两次就删掉；条数有上限，按"最近用过"淘汰。

存储：`.data/ui_memory.json`，重启还在。
"""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

MEMORY_FILE = "ui_memory.json"
MAX_ENTRIES = 400          # 全局上限，防止无限长
MAX_PER_APP = 80           # 单个程序上限
MAX_MISSES = 2             # 连续验证失败这么多次就丢掉
MIN_HITS_TO_TRUST = 0      # 0 = 第一次找到就信（但每次都要验证）
TTL_DAYS = 90              # 多久没用就自动过期：界面/软件几轮更新后旧坐标多半不对了

_lock = threading.Lock()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _similarity(a: str, b: str) -> float:
    """两个名字有多像：包含关系算 1.0，否则用编辑距离比例。"""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    shorter, longer = sorted((a, b), key=len)
    if shorter in longer:
        return 0.95
    from difflib import SequenceMatcher

    return SequenceMatcher(None, a, b).ratio()


def _norm(text: str) -> str:
    return (text or "").replace(" ", "").strip().lower()


def _age_days(updated: str) -> float:
    """条目距上次使用过了多少天。格式不对就当 0（不过期，宁可留着验证）。"""
    try:
        then = datetime.fromisoformat(updated)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, (datetime.now() - then).total_seconds() / 86400.0)


@dataclass
class UiSpot:
    """一个记住的控件位置。坐标全部是相对窗口矩形的比例。"""

    app: str                     # 程序标识，例如 "notepad.exe|Notepad"
    target: str                  # 用户/模型当时要找的东西（原话）
    text: str                    # 当时 OCR 认出来的文字（验证用）
    fx: float                    # 中心 x / 窗口宽
    fy: float                    # 中心 y / 窗口高
    fw: float = 0.0              # 控件宽 / 窗口宽（验证时裁多大一块）
    fh: float = 0.0
    hits: int = 0
    misses: int = 0
    updated: str = field(default_factory=_now)
    exe_stamp: float = 0.0      # 记录时该程序 exe 的修改时间；变了说明软件更新过，旧坐标作废

    def key(self) -> tuple[str, str]:
        return (self.app, _norm(self.target))


# 本次任务（一个进程/一次 configure 之间）的收益计数。
# 目的：不用跑对照实验也能看出记忆这轮到底帮了多少忙。
_SESSION = {
    "recall_hit": 0,    # recall() 找到了候选
    "recall_miss": 0,   # recall() 没找到
    "verified": 0,      # 裁小块验证通过、直接用了坐标（省掉一次整屏定位）
    "expired": 0,       # 验证失败，记一次 miss（连续两次就删）
    "injected": 0,      # 【已知位置】附进 screen_read 返回的次数
    "learned": 0,       # 新学到的条目（不是合并/刷新）
}


def reset_session() -> None:
    for key in _SESSION:
        _SESSION[key] = 0


def note(kind: str, n: int = 1) -> None:
    if kind in _SESSION:
        _SESSION[kind] += int(n)


def session() -> dict:
    return dict(_SESSION)


def summary_line() -> str:
    """一行人类可读的汇总。没有任何活动时返回空串。"""
    s = dict(_SESSION)
    if not any(s.values()):
        return ""
    parts = [f"验证命中 {s['verified']}（省掉整屏定位）"]
    if s["injected"]:
        parts.append(f"注入 {s['injected']} 次")
    if s["learned"]:
        parts.append(f"新学 {s['learned']} 条")
    if s["expired"]:
        parts.append(f"过期 {s['expired']} 条")
    return "界面记忆：" + "，".join(parts)


_GLOBAL: "UiMemory | None" = None
_GLOBAL_READY = False


def configure(cfg) -> "UiMemory | None":
    """按配置决定这一趟有没有界面记忆。

    `ui_memory = false` 时**返回 None，什么都不做**：不读、不写、不注入。
    这是对照实验能成立的前提——基线组跑的就是"这个模块不存在"的代码路径。
    """
    global _GLOBAL, _GLOBAL_READY
    _GLOBAL_READY = True
    reset_session()
    if cfg is None or not getattr(cfg, "ui_memory", True):
        _GLOBAL = None
        return None
    try:
        _GLOBAL = UiMemory(Path(getattr(cfg, "data_dir", ".data")))
    except Exception:
        _GLOBAL = None
    return _GLOBAL


def current() -> "UiMemory | None":
    """当前生效的记忆；没配置过或已关闭时是 None。"""
    return _GLOBAL


class UiMemory:
    def __init__(self, data_dir: str | Path = ".data", path: str | Path | None = None):
        self.data_dir = Path(data_dir)
        self.path = Path(path) if path else self.data_dir / MEMORY_FILE
        self._spots: dict[tuple[str, str], UiSpot] = {}
        self._loaded = False

    # ---------- 读写 ----------

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for item in raw.get("spots", []):
            try:
                spot = UiSpot(**item)
            except TypeError:
                continue
            if _age_days(spot.updated) > TTL_DAYS:
                note("expired")
                continue
            self._spots[spot.key()] = spot

    def _save(self) -> None:
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            payload = {"version": 1, "spots": [asdict(s) for s in self._spots.values()]}
            self.path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
            )
        except OSError:
            pass

    # ---------- 对外 ----------

    def remember(
        self,
        app: str,
        target: str,
        text: str,
        center: tuple[int, int],
        window_rect: tuple[int, int, int, int],
        box: tuple[int, int, int, int] | None = None,
        exe_stamp: float = 0.0,
    ) -> None:
        """记一条：窗口矩形 → 相对坐标。窗口尺寸变了也还能用。"""
        left, top, right, bottom = window_rect
        width, height = max(1, right - left), max(1, bottom - top)
        cx, cy = center
        if not (left <= cx <= right and top <= cy <= bottom):
            return  # 坐标在窗口外，记下来也没意义
        spot = UiSpot(
            app=app,
            target=target.strip(),
            text=text or "",
            fx=round((cx - left) / width, 4),
            fy=round((cy - top) / height, 4),
            exe_stamp=float(exe_stamp or 0.0),
        )
        if box:
            spot.fw = round((box[2] - box[0]) / width, 4)
            spot.fh = round((box[3] - box[1]) / height, 4)

        with _lock:
            self._load()
            # 同一处位置可能被起了不同的名字（"搜索框"/"顶部搜索输入框"）：
            # 坐标靠得很近就当成同一个控件，保留更常用的那个名字
            for existing in list(self._spots.values()):
                if existing.app != spot.app:
                    continue
                if abs(existing.fx - spot.fx) < 0.02 and abs(existing.fy - spot.fy) < 0.02:
                    existing.hits += 1
                    existing.updated = _now()
                    if exe_stamp:
                        existing.exe_stamp = float(exe_stamp)
                    existing.text = existing.text or spot.text
                    self._trim(app)
                    self._save()
                    return
            old = self._spots.get(spot.key())
            if old is not None:
                spot.hits = old.hits + 1
            fresh = spot.key() not in self._spots
            self._spots[spot.key()] = spot
            if fresh:
                note("learned")
            self._trim(app)
            self._save()

    def recall(self, app: str, target: str) -> UiSpot | None:
        """按目标文字找记忆。

        模型每次措辞都不一样（"网易云搜索框" / "搜索框" / "顶部搜索输入框"），
        所以先精确匹配，再在同一程序内做模糊匹配——否则永远命中不了。
        """
        with _lock:
            self._load()
            exact = self._spots.get((app, _norm(target)))
            if exact is not None:
                note("recall_hit")
                return exact
            want = _norm(target)
            if not want:
                return None
            best, best_score = None, 0.0
            for spot in self._spots.values():
                if spot.app != app:
                    continue
                score = _similarity(want, _norm(spot.target))
                if score > best_score:
                    best, best_score = spot, score
            if best is not None and best_score >= 0.6:
                note("recall_hit")
                return best
            note("recall_miss")
            return None

    def to_absolute(self, spot: UiSpot, window_rect: tuple[int, int, int, int]) -> tuple[int, int]:
        left, top, right, bottom = window_rect
        width, height = max(1, right - left), max(1, bottom - top)
        return int(left + spot.fx * width), int(top + spot.fy * height)

    def crop_rect(
        self, spot: UiSpot, window_rect: tuple[int, int, int, int]
    ) -> tuple[int, int, int, int]:
        """验证时要裁的那块：控件周围留一圈余量，字体/间距略有变化也能认出来。"""
        left, top, right, bottom = window_rect
        width, height = max(1, right - left), max(1, bottom - top)
        cx, cy = self.to_absolute(spot, window_rect)
        half_w = max(int(spot.fw * width / 2) + 24, 40)
        half_h = max(int(spot.fh * height / 2) + 16, 24)
        return (
            max(left, cx - half_w),
            max(top, cy - half_h),
            min(right, cx + half_w),
            min(bottom, cy + half_h),
        )

    def hit(self, app: str, target: str) -> None:
        with _lock:
            self._load()
            spot = self._spots.get((app, _norm(target)))
            if spot is None:
                return
            spot.hits += 1
            spot.misses = 0
            spot.updated = _now()
            self._save()

    def miss(self, app: str, target: str) -> None:
        with _lock:
            self._load()
            key = (app, _norm(target))
            spot = self._spots.get(key)
            if spot is None:
                return
            spot.misses += 1
            spot.updated = _now()
            if spot.misses >= MAX_MISSES:
                self._spots.pop(key, None)
            self._save()

    def validate_app(self, app: str, exe_stamp: float) -> int:
        """程序更新了就把它名下的记忆全部作废（返回清掉几条）。

        exe 的修改时间变了 = 这个软件换了版本，界面很可能改过；
        留着旧坐标只会反复验证失败，不如一次清干净、重新学。
        老数据没有版本戳时先"认领"当前的，不做二次清理。
        """
        if not exe_stamp:
            return 0
        with _lock:
            self._load()
            mine = [s for s in self._spots.values() if s.app == app]
            if not mine:
                return 0
            stamped = [s for s in mine if s.exe_stamp]
            if not stamped:
                for s in mine:
                    s.exe_stamp = float(exe_stamp)
                self._save()
                return 0
            if any(abs(s.exe_stamp - float(exe_stamp)) > 1e-6 for s in mine):
                for s in mine:
                    self._spots.pop(s.key(), None)
                self._save()
                return len(mine)
            return 0

    def list_for_app(self, app: str, limit: int = 8) -> list[UiSpot]:
        """这个程序里记住过的位置，最近用过的排在前面。"""
        with _lock:
            self._load()
            mine = [s for s in self._spots.values() if s.app == app]
        mine.sort(key=lambda s: (s.hits, s.updated), reverse=True)
        return mine[:limit]

    def forget(self, app: str, target: str) -> bool:
        with _lock:
            self._load()
            return self._spots.pop((app, _norm(target)), None) is not None

    def stats(self) -> dict:
        with _lock:
            self._load()
            apps: dict[str, int] = {}
            for spot in self._spots.values():
                apps[spot.app] = apps.get(spot.app, 0) + 1
            return {"total": len(self._spots), "apps": apps}

    # ---------- 内部 ----------

    def _trim(self, app: str) -> None:
        mine = [s for s in self._spots.values() if s.app == app]
        if len(mine) > MAX_PER_APP:
            for spot in sorted(mine, key=lambda s: s.updated)[: len(mine) - MAX_PER_APP]:
                self._spots.pop(spot.key(), None)
        if len(self._spots) > MAX_ENTRIES:
            ordered = sorted(self._spots.values(), key=lambda s: s.updated)
            for spot in ordered[: len(self._spots) - MAX_ENTRIES]:
                self._spots.pop(spot.key(), None)
