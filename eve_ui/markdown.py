"""把模型输出里的 markdown 结构渲染成 Qt 富文本。

为什么需要：`QLabel` 在纯文本模式下会把 markdown 表格原样显示成
`| 平台 | 会员 |`，长行自动折行后列全挤在一起，看起来"乱序"。
Qt 的富文本子集支持 `<table>`，所以这里只做最小子集：

- 表格（`| a | b |` + 分隔行 `| --- | --- |`）→ `<table>`
- `**加粗**`、行内 `代码`、`# 标题`、`- 列表`
- 网址 → 可点击链接（沿用 links 的识别规则）

不是完整的 markdown 解析器：只覆盖模型最常输出的那几种结构。
"""

from __future__ import annotations

import html
import re

from .links import _URL, _clean_url, href_for

try:
    from . import theme as _theme

    _LINK_COLOR = getattr(_theme, "ACCENT", "#5CE1E0")
except Exception:  # pragma: no cover
    _LINK_COLOR = "#5CE1E0"


_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")
_HEADING = re.compile(r"^\s*#{1,6}\s+(.*)$")
_BULLET = re.compile(r"^\s*[-*]\s+(.*)$")


def _has_table(text: str) -> bool:
    lines = text.splitlines()
    for i in range(len(lines) - 1):
        if "|" in lines[i] and _TABLE_SEP.match(lines[i + 1]):
            return True
    return False


def has_table(text: str) -> bool:
    return _has_table(text)


def looks_like_markdown(text: str) -> bool:
    """有没有值得按富文本渲染的结构。普通对话返回 False，走纯文本（更快、更原样）。"""
    if not text:
        return False
    if "```" in text or "**" in text:
        return True
    if _has_table(text):
        return True
    if any(_HEADING.match(line) or _BULLET.match(line) for line in text.splitlines()):
        return True
    return False


def _inline(raw: str) -> str:
    """行内格式：代码、加粗、链接。"""
    out: list[str] = []
    pos = 0
    for match in re.finditer(r"`([^`]+)`", raw):
        out.append(_inline_plain(raw[pos:match.start()]))
        code = html.escape(match.group(1))
        out.append(
            '<span style="background-color: rgba(255,255,255,0.10);'
            ' font-family: Consolas, monospace;">' + code + "</span>"
        )
        pos = match.end()
    out.append(_inline_plain(raw[pos:]))
    return "".join(out)


def _inline_plain(raw: str) -> str:
    pieces: list[str] = []
    last = 0
    for match in _URL.finditer(raw):
        url = _clean_url(match.group(0))
        if not url:
            continue
        start = match.start()
        end = start + len(url)
        if start > last:
            pieces.append(_bold(html.escape(raw[last:start])))
        pieces.append(
            f'<a href="{html.escape(href_for(url), quote=True)}" '
            f'style="color:{_LINK_COLOR}; text-decoration:underline;">'
            f"{html.escape(url)}</a>"
        )
        last = end
    if last < len(raw):
        pieces.append(_bold(html.escape(raw[last:])))
    return "".join(pieces)


def _bold(escaped: str) -> str:
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    return escaped


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _render_table(header: list[str], rows: list[list[str]]) -> str:
    # Qt 富文本支持有限的 CSS：border / cellpadding 用表格属性最稳
    out = ['<table border="1" cellspacing="0" cellpadding="5" width="100%">']
    if header:
        out.append("<tr>" + "".join(f"<td><b>{_inline(c)}</b></td>" for c in header) + "</tr>")
    for row in rows:
        out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in row) + "</tr>")
    out.append("</table>")
    return "".join(out)


def render_markdown(text: str) -> str:
    """markdown 子集 → Qt 富文本 HTML。"""
    lines = str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]

        # 代码块
        if line.lstrip().startswith("```"):
            block: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1  # 跳过结束 ```
            out.append(
                '<pre style="font-family: Consolas, monospace; margin: 4px 0;">'
                + html.escape("\n".join(block))
                + "</pre>"
            )
            continue

        # 表格
        if "|" in line and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):
            header = _cells(line)
            rows: list[list[str]] = []
            i += 2
            while i < len(lines) and "|" in lines[i]:
                rows.append(_cells(lines[i]))
                i += 1
            out.append(_render_table(header, rows))
            continue

        heading = _HEADING.match(line)
        if heading:
            out.append(f"<b>{_inline(heading.group(1))}</b>")
            i += 1
            continue

        bullet = _BULLET.match(line)
        if bullet:
            out.append("• " + _inline(bullet.group(1)))
            i += 1
            continue

        if not line.strip():
            out.append("")
        else:
            out.append(_inline(line))
        i += 1

    body = "<br>".join(out)
    return body
