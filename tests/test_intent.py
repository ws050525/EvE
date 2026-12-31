"""意图判档的单元测试：纯规则，不需要模型。

档位切换的准确性直接影响体验——判错会把用户正在聊的天搬进工具档，
所以边界案例（闲聊 vs 干活、含糊 vs 明确）都要钉住。

跑法： & 'D:\\python\\python.exe' tests\\test_intent.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eve_core.intent import classify_mode

CHECKS = []


def case(fn):
    CHECKS.append(fn)
    return fn


@case
def desktop_intents():
    for text in (
        "帮我打开记事本",
        "把这个文件夹里的图片移动到图片目录",
        "截图看看现在屏幕",
        "把下载的文件解压一下",
        "浏览器打开这个网址",
    ):
        assert classify_mode(text) == "desktop", text


@case
def work_intents():
    for text in (
        "帮我写一篇关于秋天的短文",
        "整理成一份周报",
        "这段代码为什么报错",
        "帮我理一下今天的待办",
        "做一份这周的汇报大纲",
    ):
        assert classify_mode(text) == "work", text


@case
def chat_intents():
    for text in ("你好", "这是什么意思", "今天天气不错", "你是谁"):
        assert classify_mode(text) == "chat", text


@case
def ambiguous_returns_none():
    # 判不出来就别乱切：返回 None，调用方保持当前档
    assert classify_mode("解释一下什么是 Agent") is None
    assert classify_mode("帮我弄一下那个东西") is None
    assert classify_mode("") is None
    assert classify_mode("   ") is None


@case
def question_form_beats_keywords():
    # 带"文件"但这些是在问，不是要动文件
    assert classify_mode("什么是文件系统") == "chat"


@case
def desktop_wins_on_tie():
    # 两边都有信号、又打平时，动真实文件的一侧优先
    assert classify_mode("整理文件夹里的文档") == "desktop"


@case
def schedule_requests_get_tool_mode():
    # chat 档没有工具；定时请求必须切到带调度工具的档位
    assert classify_mode("每天早上九点提醒我喝水") == "work"
    assert classify_mode("明天下午三点提醒我开会") == "work"
    assert classify_mode("每周五下午五点提醒我写周报") == "work"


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
