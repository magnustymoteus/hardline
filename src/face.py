"""Fixed cell terminal layout with native Kitty double-height captions."""

from time import monotonic
import captions
from art import shade, dissolve
import film
from effects import shader

MINT, GREEN, DIM, FAINT, WHITE, GOLD, RED = 158, 78, 29, 23, 194, 221, 203


def tone(a, t):
    if a["state"] == "INPUT" or a.get("question"):
        return GOLD
    if a["state"] == "ERROR":
        return RED
    if a["until"] > t:
        return MINT
    return DIM if a["state"] == "IDLE" else GREEN


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.buf = [[(" ", DIM)] * w for _ in range(h)]
        self.hits = []
        self.labels = []

    def put(self, x, y, s, c=GREEN):
        for i, k in enumerate(s):
            if 0 <= x + i < self.w and 0 <= y < self.h:
                self.buf[y][x + i] = (k, c)

    def big(self, x, y, s, c=GREEN):
        if 0 <= x < self.w and 0 <= y < self.h - 1:
            self.labels.append((x, y, captions.safe(s[: (self.w - x - 1) // 2]), c))

    def line(self, y):
        self.put(0, y, "+" + "-" * (self.w - 2) + "+", FAINT)

    def show(self, progress=1.0, leaving=False):
        # Kitty leaves the default background transparent. Reveal a dark backing
        # under the glyphs in staggered columns, keeping empty cells free of code.
        out = ["\033[H"]
        prev = None
        wipe = progress < 1 or leaving
        bg = "48;2;4;12;10"

        def cell(x, y, k, c):
            if wipe:
                fx = dissolve(x, y, self.w, self.h, progress, leaving)
                if fx:
                    symbol, level = fx
                    if not level:
                        return " ", None
                    if k != " ":
                        return symbol, MINT if level >= 10 else GREEN
            return k, c

        for y, row in enumerate(self.buf):
            if y:
                out.append("\r\n")
            for x, (k, c) in enumerate(row):
                # Portraits already have their own masked intro.
                if wipe and (leaving or not isinstance(c, tuple)):
                    k, c = cell(x, y, k, c)
                if c != prev or (x == 0 and y == 0):
                    if c is None:
                        out.append("\033[0m")
                    elif isinstance(c, tuple):
                        out.append(shade(*c))
                    else:
                        out.append(f"\033[0;{bg};38;5;{c}m")
                    prev = c
                out.append(k)
        for x, y, s, c in self.labels:
            if wipe:
                # A double-width space would paint an opaque tile in a cleared column.
                for j, k in enumerate(s):
                    col = x + 2 * j
                    k, color = cell(col, y, k, c)
                    if k != " ":
                        out.append(
                            f"\033[{y + 1};{col + 1}H\033[0;{bg};38;5;{color}m\033]66;s=2;{k}\033\\"
                        )
            else:
                out.append(
                    f"\033[{y + 1};{x + 1}H\033[0;{bg};38;5;{c}m\033]66;s=2;{s}\033\\"
                )
        return "".join(out) + "\033[0m"


def reader_rows(data):
    return len(captions.lines(data["agents"][0]["msg"], 79, 32000))


def dimensions(data):
    if data.get("reader"):
        return 168, max(19, min(49, 6 + 2 * reader_rows(data)))
    if data.get("popup"):
        return 100, 19
    if data.get("dashboard"):
        return 164, 46
    n = len(data["agents"])
    if data["expanded"]:
        return (106 if n == 1 else 164 if n == 2 else 211, 55)
    return (82 if n == 1 else 118 if n <= 3 else 152, 49)


def draw(data, w, h, now=None, controls=None):
    if now is None:
        now = monotonic()
    agents = data["agents"]
    lead = agents[0] if agents else None
    panel = data["expanded"]
    speaker = next((a for a in agents if a["key"] == data.get("speaker")), lead)
    c = Canvas(w, h)
    for y in range(h):
        c.put(0, y, "|", FAINT)
        c.put(w - 1, y, "|", FAINT)
    c.line(0)
    c.line(h - 1)
    if not controls:
        c.big(w - 9, 1, "[X]", MINT)
    c.hits.append((w - 11, 0, w - 1, 2, "dismiss" if data.get("popup") else "hide"))

    def show(a, x, y, small=False):
        col = tone(a, now)
        mode = {GOLD: "alert", RED: "error", MINT: "talk", DIM: "quiet"}.get(
            col, "live"
        )
        lines = film.portrait(a, small, now)
        wide = len(lines[0])
        dying = a.get("depart", 0)
        t = (now - (dying or a.get("born", -2))) / 1.15
        if not dying and a.get("replay") and now - a["replay"] < 2.30:
            t = (now - a["replay"]) / 1.15
            dying = t < 1
            if not dying:
                t -= 1
        effect = shader(a, now, wide, len(lines)) if not dying and t >= 1 else None
        for i, row in enumerate(lines):
            if y + i >= h:
                break
            for j, (k, light) in enumerate(row):
                if x + j >= w:
                    break
                if not light:
                    continue
                pixel = (
                    dissolve(j, i, wide, len(lines), t, bool(dying))
                    if dying or t < 1
                    else effect(j, i, k, light)
                    if effect
                    else None
                )
                if pixel:
                    k, light = pixel
                if light:
                    c.buf[y + i][x + j] = (k, (light, "talk" if pixel else mode))
        height = len(lines)
        if data.get("popup"):
            c.hits.append((1, 1, 32, 17, a["key"]))
            return
        if controls:
            c.hits.append((x, y, x + wide - 1, y + height - 1, a["key"]))
            return
        name = a["name"][:13]
        same = sorted(r["key"] for r in agents if r["name"] == a["name"])
        if len(same) > 1:
            name += f" {same.index(a['key']) + 1}"
        c.big(x + wide // 2 - len(name), y + height, name, col)
        c.hits.append((x, y, x + wide - 1, y + height + 1, a["key"]))

    if controls:
        return controls.draw(
            c,
            data,
            now,
            lambda a: show(a, 2, 1, "medium"),
        )
    if data.get("reader"):
        return reader(c, speaker["msg"], data.get("offset", 0))
    if data.get("popup"):
        show(speaker, 1, 1, True)
        label = {"DONE": "Done", "INPUT": "Input needed", "ERROR": "Error"}.get(
            speaker["state"], ""
        )
        count = speaker.get("group", 1)
        if speaker.get("question") or speaker["state"] == "INPUT":
            n = max(1, data.get("waiting", 1))
            label = "? QUESTION" if n == 1 else f"? {n} WAITING"
            c.put(
                3,
                0,
                " ? REQUEST " if n == 1 else f" ? {n} AGENTS ",
                GOLD if int(now * 3) % 3 else WHITE,
            )
            count = 1
        elif data.get("overlap"):
            c.put(3, 0, f" ! {data['overlap']} OVERLAP ", RED)
        if count > 1:
            label = f"+{count - 1} {label}"
        c.big(
            35,
            2,
            (speaker["name"][:11] + "  " + label).rstrip()[:27],
            tone(speaker, now),
        )
        captions.paint(c, speaker["msg"], 35, 5, 30, 5, 2)
        c.big(35, 16, "[Reply]", MINT)
        c.hits.append((34, 16, 50, 17, "reply"))
        return c

    show(lead, 13 if panel and len(agents) == 1 else 1, 2)
    if panel:
        if len(agents) > 1:
            show(speaker if speaker is not lead else agents[1], 83, 2)
        if len(agents) > 2:
            for y in range(4, 47):
                c.put(164, y, "|", FAINT)
            page = data["page"]
            for i, a in enumerate(agents[page * 8 : page * 8 + 8]):
                x, y = 167, 6 + i * 5
                name = ("  " if a["sub"] else "") + a["name"][:11]
                c.big(x, y, name.ljust(14) + a["state"], tone(a, now))
                c.hits.append((x, y, w - 2, y + 3, a["key"]))
            if len(agents) > 8:
                c.big(168, 46, f"{page + 1}/{(len(agents) + 7) // 8}", DIM)
        c.line(48)
        msg = speaker["msg"]
        width = (w - 8) // 2
        shown = (
            int((now - speaker["at"]) * 53) + 3
            if speaker["until"] > now
            else len(msg) + 10
        )
        captions.paint(c, msg, 4, 49, width, 2, 2, shown)
        c.big(w - 18, 53, "[Reply]", MINT)
        c.hits.append((w - 19, 53, w - 2, 54, "reply"))
    elif len(agents) > 1:
        others = agents[1:]
        if speaker in others:
            others = [speaker] + [a for a in others if a is not speaker]
        for j, a in enumerate(others[: 4 if len(others) <= 4 else 3]):
            show(
                a,
                83 + (j % 2 if len(others) > 2 else 0) * 34,
                (14 if len(others) == 1 else 5)
                + (j // 2 if len(others) > 2 else j) * 21,
                True,
            )
        if len(others) > 4:
            c.big(130, 34, "+" + str(len(others) - 3), MINT)
            c.hits.append((117, 26, 150, 44, "expand"))
    if not panel and speaker["state"] == "INPUT":
        c.put(2, h - 1, " INPUT REQUIRED ", GOLD)
    return c


def transition(before, after, phase):
    """Right-anchored reveal on a transparent terminal, with a moving seam."""
    width = max(before.w, after.w)
    height = max(before.h, after.h)
    out = Canvas(width, height)
    t = max(0.0, min(1.0, phase))
    ease = t * t * (3 - 2 * t)
    left = width - round(before.w + (after.w - before.w) * ease)
    bottom = round(before.h + (after.h - before.h) * ease)
    seam = round(left + (width - left) * ease)
    blank = (" ", None)
    for y, row in enumerate(out.buf):
        if y >= bottom:
            out.buf[y] = [blank] * width
            continue
        row[:left] = [blank] * left
        for x in range(left, width):
            src = after if x < seam else before
            j = x - width + src.w
            if j >= 0 and y < src.h:
                k, color = src.buf[y][j]
                if 0 < t < 1 and k != " " and abs(x - seam) < 3:
                    k = "10:;+$%/"[(x + 7 * y + int(t * 24)) % 8]
                    color = MINT
                row[x] = (k, color)
        if 0 < t < 1:
            row[left] = ("|", GREEN)
    if 0 < t < 1:
        out.put(left, bottom - 1, "+" + "-" * (width - left - 2) + "+", FAINT)
    # Copy complete double-cell characters only. Keep the two layers disjoint.
    for src, lo, hi in ((after, left, seam), (before, seam, width)):
        for x, y, s, color in src.labels:
            if y + 1 >= bottom:
                continue
            x += width - src.w
            start = max(0, (lo - x + 1) // 2)
            stop = min(len(s), (hi - x) // 2)
            if stop > start:
                out.labels.append((x + 2 * start, y, s[start:stop], color))
    return out


def reader(c, msg, offset):
    """Both expanded views reserve the entire interior for message text."""
    c.hits.clear()
    c.labels.clear()
    width = (c.w - 9) // 2
    count = max(1, (c.h - 6) // 2)
    if width < 18:
        return c
    total = len(captions.lines(msg, width, 32000))
    start = max(0, min(offset, total - count))
    captions.paint(c, msg, 4, 2, width, count, 2, offset=start)
    if total > count:
        progress = f"{start + 1}–{start + count} / {total}"
        c.big(c.w - 4 - 2 * len(progress), c.h - 3, progress, GREEN)
    return c
