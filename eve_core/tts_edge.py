"""微软 Edge 神经语音后端（免费、无需 Key、需联网）。

和 `PiperTts` / `GptSovitsTts` 同一套接口，`tts_backend = "edge"` 就能切换。

为什么值得单独做一个后端：
- 中文女声（晓晓/晓伊）是这批模型里最自然的之一，吐字清楚；
- 英文、中英混排都好，不像本地小模型那样把 "meeting" 念糊；
- 零下载、零显存、零成本。

代价：
- 必须联网（文本会发到微软服务器，隐私敏感的对话要留意）；
- 免费接口不支持情感风格参数，只能靠语速/音高微调；
- 偶发 403/超时（微软会更新鉴权），所以代码里带了重试。
"""

from __future__ import annotations

import asyncio
import io
import sys

# 常用中文女声，按"听起来最像助手"排序
VOICES = {
    "xiaoxiao": "zh-CN-XiaoxiaoNeural",  # 温暖、自然，默认
    "xiaoyi": "zh-CN-XiaoyiNeural",      # 更年轻活泼
    "xiaobei": "zh-CN-liaoning-XiaobeiNeural",  # 东北话
    "xiaoni": "zh-CN-shaanxi-XiaoniNeural",     # 陕西话
    "en-emily-ie": "en-IE-EmilyNeural",  # 爱尔兰英语（气质接近 FRIDAY）
    "en-sonia-uk": "en-GB-SoniaNeural",
    "en-aria-us": "en-US-AriaNeural",
}
DEFAULT_VOICE = VOICES["xiaoxiao"]


class EdgeTts:
    """Edge 神经语音的薄封装。"""

    stream_playback = False
    # 整段一次合成：Edge 每次请求都要重新握手（实测 2.4–7.4 秒），
    # 按句切会让句间空等 5–6 秒；整段一次请求 3.65 秒就能出 11.5 秒音频，
    # 标点处的停顿由 Edge 自己处理，更自然。
    whole_text = True

    def __init__(
        self,
        voice: str = DEFAULT_VOICE,
        speed: float = 1.0,
        volume: float = 1.0,
        pitch: int = 0,
        retries: int = 2,
        fx=None,
    ):
        self.voice = VOICES.get(voice, voice) or DEFAULT_VOICE
        self.speed = max(0.5, min(2.0, float(speed)))
        self.volume = max(0.0, min(1.5, float(volume)))
        self.pitch = int(pitch)  # Hz，正数更尖
        self.retries = max(1, int(retries))
        self.fx = fx
        self.error = ""
        self._sample_rate = 24000  # Edge 输出 24kHz mp3

    # ---------- 可用性 ----------

    @property
    def available(self) -> bool:
        try:
            import edge_tts  # noqa: F401
            import soundfile  # noqa: F401
        except Exception as exc:
            self.error = f"缺少依赖：{exc}"
            return False
        return True

    # ---------- 合成 ----------

    def _rate_arg(self) -> str:
        # Edge 用的是 "+15%" / "-10%" 这种相对量
        return f"{int(round((self.speed - 1.0) * 100)):+d}%"

    def _volume_arg(self) -> str:
        return f"{int(round((self.volume - 1.0) * 100)):+d}%"

    async def _synth(self, text: str) -> bytes:
        import edge_tts

        communicate = edge_tts.Communicate(
            text,
            self.voice,
            rate=self._rate_arg(),
            volume=self._volume_arg(),
            pitch=f"{self.pitch:+d}Hz",
        )
        chunks = bytearray()
        async for piece in communicate.stream():
            if piece.get("type") == "audio":
                chunks.extend(piece["data"])
        return bytes(chunks)

    def synthesize(self, text: str):
        """返回 (float32 波形, 采样率)；失败返回 (None, 0)。"""
        import numpy as np

        from eve_core.tts import clean_for_speech, apply_voice_fx

        spoken = clean_for_speech(text)
        if not spoken:
            return None, 0

        last_error = ""
        for attempt in range(self.retries):
            try:
                audio = asyncio.run(self._synth(spoken))
                if not audio:
                    last_error = "服务没有返回音频"
                    continue
                import soundfile as sf

                data, rate = sf.read(io.BytesIO(audio), dtype="float32", always_2d=True)
                wave = data.mean(axis=1).astype(np.float32)
                self._sample_rate = int(rate) or self._sample_rate
                if self.fx is not None and getattr(self.fx, "enabled", False):
                    try:
                        wave = apply_voice_fx(wave, self._sample_rate, self.fx)
                    except Exception:
                        pass
                return wave, self._sample_rate
            except Exception as exc:  # 403/超时都可能，重试一次多半能过
                last_error = f"{type(exc).__name__}: {exc}"
                continue
        self.error = f"Edge TTS 合成失败：{last_error}"
        return None, 0

    # ---------- 播放接口（和其它后端一致） ----------

    def new_session(self, on_start=None, on_done=None, on_error=None):
        from eve_core.tts import PlaybackSession

        session = PlaybackSession(self, on_start=on_start, on_done=on_done, on_error=on_error)
        session.start()
        return session

    def speak(self, text: str, on_start=None, on_error=None) -> bool:
        session = self.new_session(on_start=on_start, on_error=on_error)
        session.push(text)
        session.close()
        session.start()
        session.join()
        return session.played
