"""markdown → Qt 富文本的测试。

只测纯逻辑（HTML 字符串），不需要 Qt 窗口。
重点：表格要变成 <table>、链接可点、HTML 要转义、普通文本不能误判成 markdown。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eve_ui.markdown import has_table, looks_like_markdown, render_markdown

CHECKS = []


def case(fn):
    CHECKS.append(fn)
    return fn


@case
def plain_text_is_not_markdown():
    assert not looks_like_markdown("今天天气不错，出去走走吧。")
    assert not looks_like_markdown("文件保存在 D:/work/a.txt")
    assert not has_table("普通文本里没有表格")


@case
def table_becomes_html_table():
    text = "结果：\n| 平台 | 会员 |\n| --- | --- |\n| 腾讯 | 需要 |\n| B站 | 免费 |"
    assert has_table(text) and looks_like_markdown(text)
    html = render_markdown(text)
    assert "<table" in html and "</table>" in html
    assert "腾讯" in html and "免费" in html
    assert "<b>平台</b>" in html
    # 不能把表格分隔行当内容渲染出来
    assert "---" not in html and "|" not in html


@case
def bold_and_links_render():
    html = render_markdown("这是 **重点**，参考 https://example.com/a")
    assert "<b>重点</b>" in html
    assert '<a href="https://example.com/a"' in html


@case
def html_is_escaped():
    html = render_markdown("危险 <script>alert(1)</script> 和 <b>原样标签</b>")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


@case
def code_block_kept_as_pre():
    html = render_markdown("看这个：\n```python\nprint('hi')\n```\n就这样")
    assert "<pre" in html and "print(" in html


@case
def bullet_lists_become_dots():
    html = render_markdown("- 第一项\n- 第二项")
    assert "• 第一项" in html and "• 第二项" in html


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
