"""Activity cues for lit cells of the ASCII portrait."""

from math import cos, tau


def activity(a):
    if a["state"] != "WORK":
        return a["state"]
    text = a["msg"].lower()
    if "command" in text or "bash" in text or "shell" in text:
        return "Running"
    if any(v in text for v in ("read", "search", "grep", "glob", "fetch")):
        return "Reading"
    if "edit" in text or "write" in text or "patch" in text:
        return "Editing"
    if "coordinat" in text or "delegat" in text or text == "using agent":
        return "Coordinating"
    return "Working"


def shader(a, now, w, h):
    """Choose one motion per frame. An unchanged cell returns None."""
    kind = activity(a)
    elapsed = max(0, now - a["at"])
    tick = int(elapsed * 8)
    if kind == "Running":
        # Separate vertical streams of terminal symbols.
        def command(x, y, k, v):
            if (x * 7 + 3) % 11 > 3:
                return
            lag = (tick * 2 + x * x * 7 - y) % (h + 5)
            if lag < 5:
                return ">_$01/"[(tick + x + y) % 6], 14 - lag * 2

        return command
    if kind == "Reading":
        scan = int(elapsed * 10) % (h + 5)

        def reading(x, y, k, v):
            lag = scan - y
            if 0 <= lag < 3:
                return k, min(14, v + 9 - lag * 3)

        return reading
    if kind == "Editing":
        cursor = (tick * 3) % (w + 8)

        def edit(x, y, k, v):
            lag = cursor - x
            if 0 <= lag < 5:
                return "[]{}/+"[(x + y + tick) % 6], 14 - lag

        return edit
    if kind == "Coordinating":
        ring = (elapsed * 0.65) % 1

        def relay(x, y, k, v):
            if abs(abs(2 * x / w - 1) - ring) < 0.11:
                return k, min(14, v + 6)

        return relay
    if kind == "Working":
        # A slow pulse along the brow and temples, like reflected monitor light.
        crest = 0.36 + 0.09 * cos(tau * elapsed / 3)
        intensity = round(3 + 2 * cos(tau * elapsed / 2.5))

        def pulse(x, y, k, v):
            if abs(y / h - crest) < 0.11:
                return k, min(14, v + intensity)

        return pulse
    if kind == "DONE" and elapsed < 2.8:
        row = round(h * (2.8 - elapsed) / 1.5)
        return lambda x, y, k, v: (k, 14) if abs(row - y) < 2 else None
    return None
