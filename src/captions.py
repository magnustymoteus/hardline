"""Small, styled excerpts. Never pass terminal instructions through Markdown."""

from functools import lru_cache
from markdown_it import MarkdownIt
from wcwidth import wcwidth
import unicodedata

parser = MarkdownIt("commonmark", {"html": False})
NORMAL, QUOTE, CODE, LINK, STRONG = 194, 115, 221, "117;4", "158;1"


def safe(text):
    return "".join(
        c if wcwidth(c) == 1 and c.isprintable() else "?"
        for c in unicodedata.normalize("NFC", text)
    )


@lru_cache(maxsize=32)
def lines(msg, width, limit):
    if width < 18 or limit < 1:
        return []
    rows = []
    depth = 0
    lists = []
    marker = ""
    heading = False

    def block(chars, code=False):
        nonlocal marker
        prefix = "│ " * min(depth, 3) + marker
        marker = ""
        from collections import deque

        if code and not chars and len(rows) <= limit:
            rows.append([])
        chars = deque(chars)
        while chars and len(rows) <= limit:
            room = width - len(prefix)
            n = min(room, len(chars))
            if not code and n < len(chars) and chars[n][0] != " ":
                n = max((j for j in range(1, n) if chars[j][0] == " "), default=n)
            rows.append(
                [(k, QUOTE) for k in prefix] + [chars.popleft() for _ in range(n)]
            )
            while not code and chars and chars[0][0] == " ":
                chars.popleft()
            prefix = "│ " * min(depth, 3)

    for token in parser.parse(msg):
        kind = token.type
        if kind == "blockquote_open":
            depth += 1
        elif kind == "blockquote_close":
            depth -= 1
        elif kind == "heading_open":
            heading = True
        elif kind == "heading_close":
            heading = False
        elif kind == "ordered_list_open":
            lists.append(int(token.attrGet("start") or 1))
        elif kind == "bullet_list_open":
            lists.append(None)
        elif kind in ("ordered_list_close", "bullet_list_close"):
            lists.pop()
        elif kind == "list_item_open":
            marker = "• " if lists[-1] is None else str(lists[-1]) + ". "
            if lists[-1] is not None:
                lists[-1] += 1
        elif kind in ("fence", "code_block"):
            for line in token.content.splitlines():
                block([(k, CODE) for k in safe(line)], code=True)
        elif kind == "inline":
            chars = []
            stack = [STRONG if heading else QUOTE if depth else NORMAL]
            for t in token.children or []:
                if t.type.endswith("_open"):
                    stack.append(
                        {
                            "strong_open": STRONG,
                            "em_open": "115;3",
                            "link_open": LINK,
                        }.get(t.type, stack[-1])
                    )
                elif t.type.endswith("_close"):
                    stack.pop()
                elif t.type in ("hardbreak", "softbreak"):
                    block(chars)
                    chars = []
                else:
                    color = CODE if t.type == "code_inline" else stack[-1]
                    chars.extend((k, color) for k in safe(t.content))
            block(chars)
        if len(rows) > limit:
            break
    if len(rows) > limit:
        rows = rows[:limit]
        rows[-1] = rows[-1][: width - 1] + [("…", NORMAL)]
    return rows


def paint(canvas, msg, x, y, width, limit, step, shown=40000, offset=None):
    from itertools import groupby

    rows = (
        lines(msg, width, limit)
        if offset is None
        else lines(msg, width, 32000)[offset : offset + limit]
    )
    for i, row in enumerate(rows):
        offset = 0
        for color, group in groupby(row[: max(0, shown)], key=lambda item: item[1]):
            text = "".join(k for k, _ in group)
            canvas.big(x + 2 * offset, y + i * step, text, color)
            offset += len(text)
        shown -= len(row)
