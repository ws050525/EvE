"""语音播调试听工具：改参数 → 立刻听，不用开界面。

    & 'D:\\python\\python.exe' eve_tts.py "你好，我是伊芙"
    & 'D:\\python\\python.exe' eve_tts.py "你好" --speed 1.15 --volume 0.8
    & 'D:\\python\\python.exe' eve_tts.py "你好" --model models/voice/vits-zh-hf-theresa
    & 'D:\\python\\python.exe' eve_tts.py --list
    & 'D:\\python\\python.exe' eve_tts.py "你好" --save sample.wav --no-play

不带参数时用 config.toml 里的设置念一句默认文本。
"""

from __future__ import annotations

import argparse
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from eve_core.config import load_config
from eve_core.tts import PiperTts, SapiTts, VoiceFx


BACKENDS = ("edge", "gptsovits", "cosyvoice", "vits", "sapi")


def build_backend(name: str, voice, fx):
    """按名字造一个播报后端。返回 (引擎, 错误说明)。"""
    if name == "edge":
        from eve_core.tts_edge import EdgeTts

        engine = EdgeTts(
            voice=getattr(voice, "edge_voice", "xiaoxiao"),
            speed=voice.tts_speed,
            volume=voice.tts_volume,
            pitch=int(getattr(voice, "edge_pitch", 0)),
            fx=fx,
        )
        return engine, ("" if engine.available else engine.error)

    if name == "gptsovits":
        from eve_core.tts_gptsovits import GptSovitsTts

        engine = GptSovitsTts(
            ref_wav=voice.gpt_ref_wav,
            ref_text=voice.gpt_ref_text,
            speed=voice.tts_speed,
            half=voice.gpt_half,
            vits_path=voice.gpt_vits_path,
            t2s_path=voice.gpt_t2s_path,
            fx=fx,
        )
        return engine, ("" if engine.available else engine.error)

    if name == "cosyvoice":
        from eve_core.tts_cosy import CosyVoiceTts

        engine = CosyVoiceTts(
            model_dir=voice.cosy_model,
            speed=voice.tts_speed,
            speaker=voice.cosy_voice,
            ref_wav=voice.cosy_ref_wav,
            ref_text=voice.cosy_ref_text,
            mode=voice.cosy_mode,
            volume=voice.tts_volume,
            fx=fx,
        )
        return engine, ("" if engine.available else engine.error)

    if name == "sapi":
        engine = SapiTts(speed=voice.tts_speed)
        return engine, ("" if engine.available else engine.error)

    engine = PiperTts(
        voice.tts_model,
        speed=voice.tts_speed,
        speaker=voice.tts_speaker,
        volume=voice.tts_volume,
        noise_scale=voice.tts_noise_scale,
        noise_scale_w=voice.tts_noise_scale_w,
        fx=fx,
    )
    return engine, ("" if engine.available else engine.error)


def list_backends(voice) -> int:
    """列出五个后端各自能不能用，以及为什么不能用。"""
    print("播报后端：")
    for name in BACKENDS:
        mark = "→" if name == voice.tts_backend else " "
        engine, error = build_backend(name, voice, VoiceFx(enabled=False))
        state = "可用" if not error else f"不可用（{error[:60]}）"
        extra = ""
        if name == "edge":
            extra = f"  音色 {getattr(voice, 'edge_voice', '?')}"
        elif name == "gptsovits":
            extra = f"  参考音频 {Path(voice.gpt_ref_wav).name if voice.gpt_ref_wav else '（未配置）'}"
        print(f" {mark} {name:10s} {state}{extra}")
    print(f"\n配置里当前用的是：{voice.tts_backend}（→ 标记的那一行）")
    return 0


def list_models(root: Path) -> int:
    voice_dir = root / "models" / "voice"
    if not voice_dir.is_dir():
        print(f"没有模型目录：{voice_dir}")
        return 1
    found = 0
    for path in sorted(voice_dir.iterdir()):
        if not path.is_dir():
            continue
        # 只认 VITS：ASR / KWS 模型也带 onnx 和 tokens.txt，
        # 但拿它们去 VITS 加载会直接把进程打掉。
        if not path.name.startswith("vits"):
            continue
        if not any(p.suffix == ".onnx" for p in path.iterdir()):
            continue
        found += 1
        try:
            tts = PiperTts(path)
            if not tts.available:
                print(f"  {path.name}  （{tts.error}）")
                continue
            tts._ensure()
            print(
                f"  {path.name}  采样率 {tts._ensure().sample_rate}"
                f"  说话人 {tts._ensure().num_speakers}"
            )
        except Exception as exc:
            print(f"  {path.name}  （加载失败：{exc}）")
    if not found:
        print("没找到可用的 TTS 模型")
    return 0


def main(argv: list[str] | None = None) -> int:
    cfg = load_config()
    voice = cfg.voice

    parser = argparse.ArgumentParser(prog="eve_tts", description="语音播调试听")
    parser.add_argument("text", nargs="?", default="你好呀，我是伊芙。今天想让我帮你做点什么？")
    parser.add_argument("--model", default=voice.tts_model, help="模型目录")
    parser.add_argument("--speed", type=float, default=voice.tts_speed)
    parser.add_argument("--speaker", type=int, default=voice.tts_speaker)
    parser.add_argument("--volume", type=float, default=voice.tts_volume)
    parser.add_argument("--noise", type=float, default=voice.tts_noise_scale)
    parser.add_argument("--noise-w", type=float, default=voice.tts_noise_scale_w)
    parser.add_argument("--fx", dest="fx", action="store_true", default=voice.tts_fx,
                        help="开「AI 音色」后处理")
    parser.add_argument("--no-fx", dest="fx", action="store_false", help="关后处理，听干声")
    parser.add_argument("--warmth", type=float, default=voice.tts_fx_warmth,
                        help="低频厚度 0–0.3，大一点声音更暖")
    parser.add_argument("--clarity", type=float, default=voice.tts_fx_clarity,
                        help="中高频存在感 0–0.6，大了发燥发硬")
    parser.add_argument("--deharsh", type=float, default=voice.tts_fx_deharsh,
                        help="齿音柔化 0–0.6，大了更闷")
    parser.add_argument("--space", type=float, default=voice.tts_fx_space,
                        help="空间感 0–0.3")
    parser.add_argument("--compression", type=float, default=voice.tts_fx_compression,
                        help="压缩 0–1，大了压扁、发硬")
    parser.add_argument("--save", help="保存成 wav")
    parser.add_argument("--no-play", action="store_true", help="只合成不播放")
    parser.add_argument("--backend", choices=BACKENDS, default=voice.tts_backend,
                        help=f"播报后端，默认 {voice.tts_backend}")
    parser.add_argument("--list", action="store_true", help="列出五个后端是否可用")
    args = parser.parse_args(argv)

    if args.list:
        return list_backends(voice)

    fx = VoiceFx(
        enabled=args.fx,
        warmth=max(0.0, min(0.3, args.warmth)),
        clarity=max(0.0, min(0.6, args.clarity)),
        deharsh=max(0.0, min(0.6, args.deharsh)),
        space=max(0.0, min(0.3, args.space)),
        compression=max(0.0, min(1.0, args.compression)),
    )
    # 显式给了 --model 就用它（只在 vits 后端有意义），否则按后端配置造
    engine, error = build_backend(args.backend, voice, fx)
    if args.backend == "vits" and args.model != voice.tts_model:
        engine = PiperTts(
            args.model,
            speed=args.speed,
            speaker=args.speaker,
            volume=args.volume,
            noise_scale=args.noise,
            noise_scale_w=args.noise_w,
            fx=fx,
        )
        error = "" if engine.available else engine.error
    if error:
        print(f"不可用：{error}")
        return 2
    tts = engine

    print(f"后端 {args.backend}  语速 {voice.tts_speed}  音量 {voice.tts_volume}  "
          f"后处理 {'开' if fx.enabled else '关'}"
          + (f"（厚度 {fx.warmth} 提亮 {fx.clarity} 柔化 {fx.deharsh} "
             f"空间 {fx.space} 压缩 {fx.compression}）" if fx.enabled else ""))
    print(f"文本：{args.text}")

    samples, rate = tts.synthesize(args.text)
    if samples is None:
        print("合成失败：模型可能不认识这些字，或者模型目录不对")
        return 1
    print(f"合成 {len(samples)/rate:.2f}s @ {rate}Hz")

    if args.save:
        path = Path(args.save)
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as fh:
            fh.setnchannels(1)
            fh.setsampwidth(2)
            fh.setframerate(rate)
            fh.writeframes((samples * 32767).astype("int16").tobytes())
        print(f"已保存：{path}")

    if not args.no_play:
        # 走和界面完全一样的播报路径（逐句切分 + 一路音频流），
        # 这样"开头结尾念不全"能在命令行复现，不用开界面。
        print("播放…")
        tts.speak(args.text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
