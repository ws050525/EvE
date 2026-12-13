"""Agent 主循环：会话、工具调用、步数上限、结构化日志。

v0.4 起不再自己造 Provider，而是向 RuntimeManager 要：
档位决定 system prompt 和工具集，模型决定用哪份算力，两者解耦。
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from typing import Any, Callable

from eve_core.config import AppConfig, ModeConfig
from eve_core.events import EventBus
from eve_core.pricing import ModelPrice, price_for
from eve_core.provider import ChatResult, Provider
from eve_core.runtime import RuntimeManager
from eve_core.usage import UsageTracker

from . import checkpoint as checkpoints
from . import macros as macro_mem
from . import shared
from .checkpoint import TaskCheckpoint
from .context import (
    SUMMARY_SYSTEM,
    ContextPolicy,
    compact,
    messages_tokens,
)
from .persona import Persona
from .soul import Soul
from .tools.registry import ToolRegistry, build_default_registry

MAX_STEPS_DEFAULT = 12  # 只有配置里拿不到时才用
MIN_STEPS = 1
MAX_STEPS_CAP = 150

# 自动预算的天花板：云端窗口再大也别一上来就塞满，那是真金白银
AUTO_BUDGET_CAP = 24_000
AUTO_BUDGET_FLOOR = 1024

ConfirmFn = Callable[[Any, dict[str, Any]], bool]


class Agent:
    def __init__(
        self,
        cfg: AppConfig,
        mode_name: str | None = None,
        runtime: RuntimeManager | None = None,
        bus: EventBus | None = None,
    ):
        self.cfg = cfg
        self.bus = bus or EventBus()
        self.runtime = runtime or RuntimeManager(cfg, on_event=self._emit_runtime)
        # 视觉工具要用 agent 自己的 runtime：本地视觉引擎只能起一个，不能各开各的
        self.registry: ToolRegistry = build_default_registry(cfg, self.runtime, lambda: self.provider)
        self.persona = Persona()
        self.usage = UsageTracker()
        self.soul = Soul(cfg)
        self.macros = macro_mem.MacroStore(cfg.data_dir)
        self.macro_enabled = bool(getattr(cfg, "macro_enabled", True))
        # 界面记忆：关掉时后面所有读写/注入都不存在（对照实验的基线靠它）
        try:
            from eve_core import uimemory

            uimemory.configure(cfg)
        except Exception:
            pass
        self.mode_name = mode_name or cfg.default_mode
        self.mode: ModeConfig
        self.messages: list[dict[str, Any]] = []
        self._summary: str = ""  # 已经被压掉的早先轮次的摘要
        self._context_limit: int = 0  # 运行时覆盖：0 = 跟随配置/自动
        self._max_steps: int = getattr(cfg, "max_steps", MAX_STEPS_DEFAULT)
        self._model_override: str | None = None
        self._provider: Provider | None = None
        self._provider_model_id: str = ""
        self._cancelled = False  # 用户按了停止；每一步之间检查一次
        self._checkpoint: TaskCheckpoint | None = None
        self._activate(self.mode_name, reset=True)

    # ---------- 档位与模型 ----------

    @property
    def model_id(self) -> str:
        return self._model_override or self.mode.model

    @property
    def provider(self) -> Provider:
        """懒加载：只有真的要发请求时才拉起引擎。

        这样 /models、/scan、/key 这些命令不需要等模型加载。
        """
        model_id = self.model_id
        if self._provider is None or self._provider_model_id != model_id:
            self._provider = self.runtime.provider_for(model_id)
            self._provider_model_id = model_id
        return self._provider

    def _activate(self, name: str, reset: bool) -> None:
        mode = self.cfg.mode(name)
        system = mode.system_prompt.read_text(encoding="utf-8").strip()

        self.mode_name = name
        self.mode = mode
        self._provider = None  # 档位变了，下次用到再解析
        self._provider_model_id = ""
        # 步数按档位走：复杂任务（查资料 → 写文件 → 做 PPT）给得多，陪聊给得少
        steps = int(getattr(mode, "max_steps", 0) or self.cfg.max_steps)
        self._max_steps = max(MIN_STEPS, min(MAX_STEPS_CAP, steps))
        self.active_tools = [t for t in mode.tools if self.registry.has(t)]
        missing = [t for t in mode.tools if not self.registry.has(t)]

        if reset or not self.messages:
            self.messages = [{"role": "system", "content": system}]
            self._summary = ""
        else:
            self.messages[0] = {"role": "system", "content": system}

        self._warn = (
            f"档位 '{name}' 配置了尚未实现的工具：{', '.join(missing)}" if missing else ""
        )

    @property
    def warning(self) -> str:
        return getattr(self, "_warn", "")

    def switch_mode(self, name: str) -> str:
        """切档会重置上下文——不同档位的 system prompt 与工具集不同，混着聊没有意义。"""
        self._model_override = None
        self._activate(name, reset=True)
        return f"已切换到{self.mode.display}档，模型 {self.model_id}"

    @property
    def mode_label(self) -> str:
        return self.mode.display

    def switch_model(self, model_id: str) -> str:
        """只为当前档位换模型，保留对话上下文。"""
        model = self.cfg.model(model_id)
        previous = self._model_override
        self._model_override = model_id
        self._provider = None
        self._provider_model_id = ""
        try:
            self.provider  # 立即加载，好把失败尽早暴露给用户
        except Exception:
            self._model_override = previous  # 切失败就退回原模型
            raise
        status = self.runtime.status()
        detail = f"，加载 {status.load_seconds}s" if status.load_seconds else ""
        return f"当前档位已切到模型 {model_id}（{model.label}{detail}）"

    def reset(self) -> None:
        self._activate(self.mode_name, reset=True)

    def forget_provider(self) -> None:
        """丢掉缓存的 provider，下次请求重新解析（改 Key 之后要调它）。"""
        self._provider = None
        self._provider_model_id = ""

    # ---------- 中断 ----------

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def cancel(self) -> None:
        """请求停止。当前这步（模型请求 / 工具执行）跑完就退出循环。

        没法中途掐断一个已经发出的 HTTP 请求，所以停止是"这一步结束后停"。
        """
        self._cancelled = True

    # ---------- 断点续跑 ----------

    @property
    def todo(self):
        todo = getattr(self.registry, "todo", None)
        return todo

    def todo_items(self) -> list[dict[str, str]]:
        todo = self.todo
        if todo is None:
            return []
        return [{"content": item.content, "status": item.status} for item in todo.items]

    @property
    def checkpoint(self) -> TaskCheckpoint | None:
        return self._checkpoint

    def _save_checkpoint(
        self, reason: str, step: int, request: str
    ) -> TaskCheckpoint | None:
        if not request:
            return None
        snapshot = checkpoints.build(
            mode=self.mode_name,
            model=self.model_id,
            reason=reason,
            step=step,
            max_steps=self._max_steps,
            request=request,
            todo=self.todo_items(),
            messages=self.messages,
            previous=self._checkpoint,
        )
        try:
            checkpoints.save(snapshot, self.cfg.data_dir)
        except OSError:
            return None
        self._checkpoint = snapshot
        self.bus.emit(
            "checkpoint_saved",
            id=snapshot.id,
            reason=reason,
            done=snapshot.done_steps,
            total=len(snapshot.todo),
            files=len(snapshot.files),
            request=snapshot.request[:120],
        )
        return snapshot

    def _clear_checkpoint(self) -> None:
        """这个任务做完了，把它自己的存档删掉。**不动别人的断点**。"""
        snapshot = self._checkpoint
        self._checkpoint = None
        if snapshot is None:
            return
        checkpoints.clear(self.cfg.data_dir, snapshot.id)

    def resume(self, task_id: str | None = None) -> str | None:
        """准备续跑：把上次的上下文、计划捞回来，返回给模型看的"上次进度"。

        不给 task_id 就续最新那份；给了就续断点列表里指定的那条。
        没存过断点返回 None。调用方拿到 brief 之后照常 send(brief) 就行。
        """
        snapshot = checkpoints.load(self.cfg.data_dir, task_id)
        if snapshot is None:
            return None

        if snapshot.mode and snapshot.mode != self.mode_name:
            self._activate(snapshot.mode, reset=False)

        system = None
        if self.messages and self.messages[0].get("role") == "system":
            system = self.messages[0]
        restored = [m for m in snapshot.messages if m.get("role") != "system"]
        self.messages = ([system] if system else []) + restored

        self._checkpoint = snapshot
        if self.todo is not None and snapshot.todo:
            self.todo.write(snapshot.todo)

        self.bus.emit(
            "task_resumed", id=snapshot.id, request=snapshot.request[:120]
        )
        return snapshot.brief()

    # ---------- 事件 ----------

    def _emit_runtime(self, kind: str, data: dict[str, Any]) -> None:
        """把核心层的事件转发到自己的总线。"""
        self.bus.emit(kind, **data)

    def _outgoing(self) -> list[dict[str, Any]]:
        """把人格状态、历史摘要、共享笔记临时拼进 system prompt，不改动会话本身。"""
        summary = getattr(self, "_summary", "")
        # 黑板和灵魂都按预算缩放：小预算时少放点，别把上下文挤爆
        budget = self.context_policy.max_prompt_tokens
        # 灵魂文件排最前：和档位说明冲突时，以用户手写的偏好为准
        soul_block = self.soul.prompt_block(chars=max(400, min(1400, budget // 16)))
        shared_block = shared.board_for(self.cfg.data_dir).prompt_block(
            limit=max(1, min(6, budget // 400)),
            chars=max(100, min(600, budget // 8)),
        )
        tail = "\n\n".join(
            part
            for part in (
                self.persona.prompt_extra(),
                f"## 先前对话摘要\n{summary}" if summary else "",
                shared_block,
            )
            if part
        )
        out = list(self.messages)
        if out and out[0].get("role") == "system":
            # 灵魂文件放最前面（提示词里也是这么说的），其余附加信息放最后
            content = out[0]["content"]
            if soul_block:
                content = soul_block + "\n\n" + content
            if tail:
                content = content + "\n\n" + tail
            out[0] = {"role": "system", "content": content}
        return out

    # ---------- 上下文预算 ----------

    @property
    def context_policy(self) -> ContextPolicy:
        """prompt 预算：运行时覆盖 > 档位 > 全局 > 按窗口自动，最后按真实窗口兜底。"""
        model = self.cfg.model(self.model_id)
        ctx = model.ctx or 8192
        ceiling = max(512, ctx - self.mode.max_tokens - 128)

        budget = self._context_limit or self.mode.context_tokens or self.cfg.context_tokens
        if budget <= 0:  # 自动：窗口减去输出和一点余量，再封顶
            budget = ctx - self.mode.max_tokens - 512
            budget = min(AUTO_BUDGET_CAP, max(AUTO_BUDGET_FLOOR, budget))
        budget = max(AUTO_BUDGET_FLOOR, budget)

        return ContextPolicy(
            max_prompt_tokens=min(budget, ceiling),
            keep_recent_turns=max(1, self.cfg.keep_recent_turns),
            summary_max_tokens=min(800, max(200, budget // 6)),
        )

    @property
    def context_limit(self) -> int:
        """当前生效的预算（0 表示"自动"这个设定本身，不是 0 token）。"""
        return self.context_policy.max_prompt_tokens

    @property
    def context_setting(self) -> int:
        """用户设定的预算：0 = 自动。跟 context_limit（生效值）不是一回事。"""
        return self._context_limit

    @property
    def max_steps(self) -> int:
        return self._max_steps

    def set_context_limit(self, tokens: int) -> str:
        """运行时改预算；传 0 回到"自动"。立刻生效，下一轮就按新预算裁。"""
        tokens = int(tokens)
        if tokens < 0:
            tokens = 0
        if tokens > AUTO_BUDGET_CAP:
            tokens = AUTO_BUDGET_CAP
        self._context_limit = tokens
        budget = self.context_policy.max_prompt_tokens
        label = "自动" if tokens == 0 else f"{tokens} tokens"
        return f"上下文预算已设为 {label}（当前生效 {budget} tokens）"

    def set_max_steps(self, steps: int) -> str:
        steps = max(MIN_STEPS, min(MAX_STEPS_CAP, int(steps)))
        self._max_steps = steps
        return f"步数上限已设为 {steps} 步"

    @property
    def context_usage(self) -> tuple[int, int]:
        """(当前估算 token, 预算)；给 /status 与界面用。"""
        return messages_tokens(self._outgoing()), self.context_policy.max_prompt_tokens

    @property
    def summary(self) -> str:
        """已经被压掉的早先轮次的摘要（空串表示还没压过）。"""
        return self._summary

    def _enforce_context(self) -> None:
        """请求前压一次上下文。没超预算就什么都不做，所以可以每步都调。"""
        policy = self.context_policy
        before, _ = self.context_usage
        if before <= policy.max_prompt_tokens:
            return

        self.bus.emit(
            "context_compacting", tokens=before, budget=policy.max_prompt_tokens
        )
        self.messages, self._summary, report = compact(
            self.messages, policy, summary=self._summary, summarize=self._summarize
        )
        self.bus.emit(
            "context_compacted",
            dropped_turns=report.dropped_turns,
            summarized=report.summarized,
            truncated_chars=report.truncated_chars,
            tokens_before=report.tokens_before,
            tokens_after=report.tokens_after,
        )

    def _summarize(self, text: str, max_tokens: int) -> str:
        """让当前模型把老对话压成摘要。失败会抛出去，由 compact 兜底。"""
        result = self.provider.chat(
            [
                {"role": "system", "content": SUMMARY_SYSTEM},
                {"role": "user", "content": text},
            ],
            None,
            max_tokens=max_tokens,
            temperature=0.2,
        )
        # 摘要也是一次真实调用，同样要记账——不然云端账单会"看不见"这一块
        self._record_usage(result.usage, result.latency_ms, kind="summary")
        return (result.content or "").strip()

    # ---------- 用量与花费 ----------

    @property
    def price(self) -> ModelPrice:
        return price_for(self.cfg.model(self.model_id))

    def _record_usage(
        self, usage: dict[str, Any] | None, latency_ms: int = 0, kind: str = "chat"
    ):
        price = self.price
        call = self.usage.record(self.model_id, usage, price, latency_ms, kind)
        totals = self.usage.totals()
        self.bus.emit(
            "usage",
            model=self.model_id,
            call_kind=kind,
            prompt_tokens=call.usage.prompt,
            completion_tokens=call.usage.completion,
            cached_tokens=call.usage.cached,
            cost=call.cost,
            free=price.free,
            currency=price.currency,
            session_cost=totals.cost,
            session_prompt=totals.usage.prompt,
            session_completion=totals.usage.completion,
        )
        return call

    def usage_summary(self) -> dict[str, Any]:
        """会话账本，给 /cost 与状态栏用。累计跨档位保留。"""
        totals = self.usage.totals()
        return {
            "cost": totals.cost,
            "calls": totals.calls,
            "prompt": totals.usage.prompt,
            "completion": totals.usage.completion,
            "cached": totals.usage.cached,
            "per_model": self.usage.per_model(),
        }

    # ---------- 流式 ----------

    def _stream_once(self, user_text: str, step: int) -> str | None:
        """流式跑一轮；一个 token 都没吐时返回 None，让调用方回退到普通请求。"""
        started = time.perf_counter()
        parts: list[str] = []
        captured: dict[str, Any] = {}  # 云端会在最后一个 SSE 块里给 usage
        try:
            for delta in self.provider.stream(
                self._outgoing(),
                None,
                max_tokens=self.mode.max_tokens,
                temperature=self.mode.temperature,
                on_usage=captured.update,
            ):
                parts.append(delta)
                self.bus.emit("reply_chunk", text=delta)
        except Exception as exc:
            self.bus.emit("error", message=str(exc), step=step)
            raise

        if not parts:
            return None

        raw = "".join(parts)
        latency_ms = int((time.perf_counter() - started) * 1000)
        self.messages.append({"role": "assistant", "content": raw})
        final = self.persona.decorate(raw, mode=self.mode_name)
        self._log(
            ChatResult(content=raw, model=self.model_id, latency_ms=latency_ms), step, user_text
        )
        call = self._record_usage(captured, latency_ms)
        self.bus.emit(
            "reply_done",
            text=final,
            latency_ms=latency_ms,
            usage=captured,
            cost=call.cost,
            session_cost=self.usage.session_cost,
            free=self.price.free,
            model=self.model_id,
        )
        return final

    # ---------- 语义动作回放（省步数的快路）----------

    def _try_macro(self, text: str, confirm: ConfirmFn | None) -> str | None:
        """命中记忆就整条回放，一个模型 token 都不花。没命中/回放失败返回 None。"""
        if not self.macro_enabled or not self.active_tools:
            return None
        # 不在这里卡"是否完全权限"：确认策略交给 dispatch，
        # 用户点了拒绝会返回 [denied]，回放自然失败并交回给模型
        macro, _score = self.macros.match(text)
        if macro is None:
            return None

        def dispatch(name: str, args: dict[str, Any]) -> str:
            return self.registry.dispatch(
                name,
                args,
                allowed=set(self.active_tools),
                confirm=confirm,
                require_confirm=self.mode.require_confirm,
                auto_ok=True,
            )

        def log(step, out: str) -> None:
            self._log_action(f"macro:{step.do}", {"target": step.target or step.app or step.keys}, out)
            self.bus.emit(
                "tool_end", name=f"翻记忆·{step.describe()}", ok=not out.startswith("[error]"), result=out[:120]
            )

        values = macro_mem.fill_slots(macro, text)
        if macro.patterns and not values:
            # 这条记忆要靠参数（比如歌名），但这句里没抽到，别硬放
            self.bus.emit("macro_miss", name=macro.name, detail="没抽到参数")
            return None

        ok, lines = macro_mem.replay(
            macro, dispatch, set(self.active_tools), log=log, values=values
        )
        self.macros.record_hit(macro, ok)
        if not ok:
            self.bus.emit("macro_miss", name=macro.name, detail=lines[-1] if lines else "")
            return None

        verified = ""
        if macro.verify:
            probe = dispatch("screen_read", {"question": macro.verify})
            self._log_action("screen_read", {"question": macro.verify}, probe)
            verified = (probe or "").splitlines()[-1][:120]

        chain = "\n".join(f"  {index}. {line}" for index, line in enumerate(lines, 1))
        tail = f"\n验证：{verified}" if verified else ""
        return (
            f"（按记忆直接执行「{macro.name}」，{len(lines)} 步全部成功，没有调用模型）\n{chain}{tail}"
        )

    # ---------- 主循环 ----------

    def send(self, text: str, confirm: ConfirmFn | None = None) -> str:
        self._cancelled = False
        # 共享笔记里要能看出"这是谁写的"：档位 + 这句请求的开头
        label = (text or "").strip().replace("\n", " ")
        if label.startswith("（续跑）"):
            label = "续跑"
        shared.set_source(
            f"{self.mode_label}·{label[:12]}" if label else self.mode_label
        )
        self.persona.observe_user(text)
        self.bus.emit("user_message", text=text, protest_level=self.persona.protest_level)
        self.messages.append({"role": "user", "content": text})

        # 先确保模型可用：这样事件顺序是 engine_starting -> engine_ready -> thinking
        try:
            _ = self.provider
        except Exception as exc:
            self.bus.emit("error", message=str(exc), step=0)
            raise

        # 罢工时不给工具：模型只能说话，不能动手
        schemas = self.registry.schemas(self.active_tools) if self.persona.allow_tools else []

        # 语义动作记忆：这套操作做过，直接回放，一次模型调用都不花
        replayed = self._try_macro(text, confirm)
        if replayed is not None:
            self.messages.append({"role": "assistant", "content": replayed})
            self.bus.emit(
                "reply_done",
                text=replayed,
                latency_ms=0,
                usage={},
                cost=0.0,
                session_cost=self.usage.session_cost,
                free=True,
                model="macro-replay",
            )
            return replayed

        # 鬼打墙检测：连着做同一个动作，说明它卡住了，再走也是白花钱
        last_signature = None
        repeats = 0

        for step in range(1, self._max_steps + 1):
            if self.cancelled:
                self._save_checkpoint("cancelled", step, text)
                return "（已停止：这是你按下的停止，不是出错。进度已存档，点「继续」可以接着做）"
            # 每步都量一次：工具结果可能刚把窗口顶爆，必须在发请求前压回去
            self._enforce_context()
            self.bus.emit("thinking", step=step, model=self.model_id)

            # 没有工具时才走流式：工具调用不适合在 MVP 里分片拼装
            if not schemas:
                streamed = self._stream_once(text, step)
                if streamed is not None:
                    self._clear_checkpoint()
                    return streamed

            try:
                result = self.provider.chat(
                    self._outgoing(),
                    schemas,
                    max_tokens=self.mode.max_tokens,
                    temperature=self.mode.temperature,
                )
            except Exception as exc:
                self._save_checkpoint("error", step, text)
                self.bus.emit("error", message=str(exc), step=step)
                raise
            self._log(result, step, text)
            call = self._record_usage(result.usage, result.latency_ms)

            if result.finish_reason == "length":
                # 输出被 max_tokens 砍了：工具参数会变成非法 JSON，正文也会是半句
                self.bus.emit("truncated", step=step, model=self.model_id)

            if not result.tool_calls:
                self.messages.append({"role": "assistant", "content": result.content})
                final = self.persona.decorate(result.content, mode=self.mode_name)
                self._clear_checkpoint()
                self.bus.emit(
                    "reply_done",
                    text=final,
                    latency_ms=result.latency_ms,
                    usage=result.usage,
                    cost=call.cost,
                    session_cost=self.usage.session_cost,
                    free=self.price.free,
                    model=result.model or self.model_id,
                )
                return final

            self.messages.append(
                {
                    "role": "assistant",
                    "content": result.content or "",
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": json.dumps(call.arguments, ensure_ascii=False),
                            },
                        }
                        for call in result.tool_calls
                    ],
                }
            )

            for call in result.tool_calls:
                if self.cancelled:
                    break
                signature = (call.name, json.dumps(call.arguments, sort_keys=True, ensure_ascii=False))
                if signature == last_signature:
                    repeats += 1
                else:
                    last_signature, repeats = signature, 1
                if repeats >= 3:
                    # 同一个动作连着做第三次：多半是上一步没生效、它在反复试
                    self._save_checkpoint("stuck", step, text)
                    self.bus.emit("stuck", step=step, tool=call.name)
                    return (
                        f"（同一个动作「{call.name}」连续做了 {repeats} 次，我先停下了——"
                        "多半是那一步没生效、或者我看错界面了。"
                        "进度已存档：告诉我该换个什么思路，或者点「继续」我会带着这条提醒重试）"
                    )
                self.bus.emit("tool_start", name=call.name, args=call.arguments)
                output = self.registry.dispatch(
                    call.name,
                    call.arguments,
                    allowed=set(self.active_tools),
                    confirm=confirm,
                    require_confirm=self.mode.require_confirm,
                    auto_ok=getattr(self.cfg, "auto_confirm", False),
                )
                ok = not output.startswith(("[error]", "[denied]"))
                self.bus.emit("tool_end", name=call.name, ok=ok, result=output[:200])
                self._log_action(call.name, call.arguments, output)
                self.messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "name": call.name,
                        "content": self._cap_tool_output(output),
                    }
                )

        self._save_checkpoint("steps_limit", self._max_steps, text)
        return (
            f"（已达 {self._max_steps} 步上限，先停在这里。进度已存档，"
            "点「继续」可以接着做，或者调高步数上限）"
        )

    # ---------- 日志 ----------

    def _cap_tool_output(self, output: str) -> str:
        """一条工具结果最多留多少字符。

        网页正文、目录列表这类东西动辄上万字，原样塞进历史会直接吃掉整个窗口，
        之后每步都要靠截断来救。从入库处就卡住，比事后补救便宜得多。
        """
        limit = max(500, self.cfg.tool_output_chars)
        if len(output) <= limit:
            return output
        dropped = len(output) - limit
        return f"{output[:limit]}\n…（工具输出过长，已省略 {dropped} 字符）"

    def _log_action(self, name: str, args: dict[str, Any], output: str) -> None:
        """动手的事单独记一份，便于回放追责。"""
        try:
            self.cfg.log_dir.mkdir(parents=True, exist_ok=True)
            path = self.cfg.log_dir / f"actions-{datetime.now():%Y-%m-%d}.jsonl"
            record = {
                "ts": datetime.now().isoformat(timespec="seconds"),
                "mode": self.mode_name,
                "model": self.model_id,
                "tool": name,
                "args": args,
                "result": output[:300],
            }
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _log(self, result: ChatResult, step: int, user_text: str) -> None:
        try:
            self.cfg.log_dir.mkdir(parents=True, exist_ok=True)
            path = self.cfg.log_dir / f"{datetime.now():%Y-%m-%d}.jsonl"
            record = {
                "ts": datetime.now().isoformat(timespec="seconds"),
                "mode": self.mode_name,
                "model": result.model or self.model_id,
                "step": step,
                "latency_ms": result.latency_ms,
                "usage": result.usage,
                "user": user_text[:500],
                "reply": (result.content or "")[:500],
                "tool_calls": [c.name for c in result.tool_calls],
            }
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass  # 日志失败不影响对话
