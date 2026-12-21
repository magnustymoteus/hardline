"""Terminal colors and dissolve effects."""

from functools import lru_cache


@lru_cache(maxsize=256)
def shade(level, mode):
    if not level:
        return "\033[0m"
    v = level / 14
    r, g, b = {
        "alert": (255, 176, 49),
        "error": (253, 76, 67),
        "talk": (161, 255, 177),
        "quiet": (66, 183, 99),
        "live": (100, 231, 124),
    }[mode]
    fg = [int(k * (0.35 + 0.65 * v)) for k in (r, g, b)]
    bg = [int(k * 0.49 * v**1.25) for k in (r, g, b)]
    return "\033[38;2;%d;%d;%d;48;2;%d;%d;%dm" % tuple(fg + bg)


RAIN = "0123456789!@#$%&*+/?<>:;=|{}[]"


def dissolve(x, y, w, h, t, reverse=False):
    """Staggered vertical trails. None preserves the underlying cell."""
    wave = (x * 71 + x * x * 37) % 109 / 109
    pos = t * 1.72 - wave * 0.43 - y / h
    if pos > 0.28:
        return (" ", 0) if reverse else None
    if pos < 0:
        return None if reverse else (" ", 0)
    char = RAIN[(int(t * 22) * 17 + x * 7 + 31 * y + x * y) % len(RAIN)]
    return char, 14 if pos < 0.08 else max(3, round(13 - pos * 36))
