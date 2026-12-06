"""把多个数据集合并成一个，可以按语种做平衡。

    & 'D:\\python\\python.exe' tools\\merge_datasets.py models/dataset-cn models/dataset-jp --out models/dataset-mix --balance

为什么需要平衡：GPT-SoVITS 的文本是多语种共享一套音素表，
哪个语言样本多，发音知识就偏向那边。日文如果比中文多好几倍，
中文的咬字会变差、口音变重。所以要按语种把数量拉平。

平衡的做法是**重复少数语种的条目**（在 list.txt 里多写几行），
不是复制音频文件——训练时重复采样是常规做法，不会额外占磁盘。
"""

from __future__ import annotations

import argparse
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_rows(dataset: Path) -> list[tuple[Path, str, str, str]]:
    """读 list.txt：wav路径|说话人|语种|文本。"""
    list_file = dataset / "list.txt"
    rows: list[tuple[Path, str, str, str]] = []
    for line in list_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("|")
        if len(parts) != 4:
            print(f"  跳过异常行：{line[:60]}")
            continue
        wav = Path(parts[0])
        if not wav.is_absolute():
            wav = (dataset / wav).resolve()
        if not wav.exists():
            print(f"  跳过缺失音频：{wav.name}")
            continue
        rows.append((wav, parts[1], parts[2], parts[3]))
    return rows


def balance(rows: list[tuple[Path, str, str, str]], cap_ratio: float) -> list[tuple[Path, str, str, str]]:
    """把少的语种重复到最多的 cap_ratio 倍。"""
    by_lang: dict[str, list[tuple[Path, str, str, str]]] = defaultdict(list)
    for row in rows:
        by_lang[row[2]].append(row)
    if len(by_lang) < 2:
        return rows

    biggest = max(len(items) for items in by_lang.values())
    target = int(biggest * cap_ratio)
    print(f"  平衡目标：每个语种约 {target} 条（最多语种 {biggest} 条 × {cap_ratio}）")

    merged: list[tuple[Path, str, str, str]] = []
    for lang, items in by_lang.items():
        count = len(items)
        repeat = max(1, round(target / count))
        expanded = items * repeat
        # 重复时打散，别让同一句连着出现
        merged.extend(expanded)
        print(f"  {lang}: {count} 条 × {repeat} = {len(expanded)} 条")
    return merged


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="merge_datasets", description="合并数据集（可按语种平衡）")
    parser.add_argument("datasets", nargs="+", help="一个或多个数据集目录")
    parser.add_argument("--out", default="models/dataset-mix", help="输出目录")
    parser.add_argument("--balance", action="store_true", help="按语种重复少数语言，拉平数量")
    parser.add_argument(
        "--cap-ratio",
        type=float,
        default=1.0,
        help="少数语种重复到「最多语种 × 这个比例」（默认 1.0 完全拉平）",
    )
    parser.add_argument("--speaker", default="", help="统一说话人标记（留空沿用各数据集的）")
    args = parser.parse_args(argv)

    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    wav_dir = out / "wavs"
    wav_dir.mkdir(parents=True, exist_ok=True)

    rows: list[tuple[Path, str, str, str]] = []
    for item in args.datasets:
        dataset = Path(item)
        if not dataset.is_absolute():
            dataset = ROOT / dataset
        if not (dataset / "list.txt").exists():
            print(f"跳过 {dataset}：没有 list.txt")
            continue
        loaded = load_rows(dataset)
        print(f"{dataset.name}: {len(loaded)} 条")
        rows.extend(loaded)

    if not rows:
        print("没有可用数据")
        return 1

    before = Counter(row[2] for row in rows)
    print(f"合并前：{dict(before)} 共 {len(rows)} 条")

    if args.balance:
        rows = balance(rows, args.cap_ratio)

    # 复制音频（重名要加前缀，CN/JP 常有同名文件）
    used: set[str] = set()
    final: list[str] = []
    for wav, spk, lang, text in rows:
        name = wav.name
        if name in used:
            name = f"{wav.parent.name}-{name}" if wav.parent.name not in ("wavs", "") else f"{lang}-{name}"
        if name in used:
            index = 2
            while f"{name}-{index}" in used:
                index += 1
            name = f"{name}-{index}"
        used.add(name)
        target = wav_dir / name
        if not target.exists():
            shutil.copyfile(wav, target)
        final.append(f"{target.as_posix()}|{args.speaker or spk}|{lang}|{text}")

    list_path = out / "list.txt"
    list_path.write_text("\n".join(final) + "\n", encoding="utf-8")

    after = Counter(row.split("|")[2] for row in final)
    print(f"合并后：{dict(after)} 共 {len(final)} 条")
    print(f"清单：{list_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
