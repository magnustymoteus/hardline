"""Ephemeral one-line draft. No terminal injection or automatic submission."""

import codecs
import re
import subprocess
from textwrap import wrap
from captions import safe
from face import Canvas, MINT, WHITE, GOLD, DIM


class Draft:
    def __init__(self, data):
        self.target = dict(
            next(
                (a for a in data["agents"] if a["key"] == data["speaker"]),
                data["agents"][0],
            )
        )
        self.text = ""
        self.error = ""
        self.decoder = codecs.getincrementaldecoder("utf8")("replace")
        self.pasting = False
        self.partial = b""
        self.overflow = False

    def feed(self, keys):
        start, end = b"\x1b[200~", b"\x1b[201~"
        keys = self.partial + keys
        self.partial = b""
        if not self.pasting:
            if keys in (b"\x1b", b"\x03"):
                return "cancel"
            if keys == b"\x15":
                self.text = self.error = ""
                self.decoder.reset()
                self.overflow = False
                return
            if self.overflow:
                return
            if keys in (b"\x7f", b"\x08"):
                self.text = self.text[:-1]
                self.error = ""
                return
            if keys == b"\r" and self.text.strip():
                return "copy"
            if keys.startswith(b"\x1b") and not (
                keys.startswith(start) or start.startswith(keys)
            ):
                return
        # The terminal can split either paste delimiter across reads. Never
        # interpret pasted CRs or shortcuts as a separate user confirmation.
        for n in range(min(5, len(keys)), 0, -1):
            if keys[-n:] in (start[:n], end[:n]):
                self.partial, keys = keys[-n:], keys[:-n]
                break
        for chunk in re.split(rb"(\x1b\[20[01]~)", keys):
            if chunk in (start, end):
                self.pasting = chunk == start
                continue
            s = self.decoder.decode(chunk).replace("\n", " ").replace("\r", " ")
            text = self.text + "".join(c for c in s if c.isprintable())
            if len(text) > 1000:
                self.overflow = True
            self.text = text[:1000]
        self.error = "Too long (1000 max). Ctrl+U to clear." if self.overflow else ""

    def copy(self):
        try:
            subprocess.run(
                ["wl-copy"],
                input=self.text.encode(),
                check=True,
                timeout=2,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except (OSError, subprocess.SubprocessError):
            self.error = "Copy failed. Enter to retry."
            return False

    def draw(self, w, h):
        c = Canvas(w, h)
        c.line(0)
        c.line(h - 1)
        a = self.target
        label = a["app"] + " / " + a["project"]
        c.big(3, 1, "Reply  " + label[:37], MINT)
        lines = wrap(
            safe(self.text) + "_", 46, replace_whitespace=False, drop_whitespace=False
        )
        for i, line in enumerate(lines[-5:]):
            c.big(3, 4 + 2 * i, line, WHITE)
        c.big(
            3,
            14,
            self.error or "Enter sends  ·  Ctrl+Y copies  ·  Esc cancels",
            GOLD if self.error else MINT,
        )
        c.big(3, 16, "Verified Kitty sessions only", DIM)
        return c
