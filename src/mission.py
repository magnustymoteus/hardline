"""Hardline on-demand operator views. No sending until the review step."""

import os, subprocess as sp, time, textwrap
import re
import select
import activity_log as log
import records
from captions import safe
from reply import Draft
from face import MINT, WHITE, GOLD, RED, GREEN, DIM

TITLES = {
    "l": "MISSION CONTROL",
    "x": "FILE OVERLAPS",
    "d": "LIVE DIFF",
    "t": "TIMELINE",
    "o": "OPERATOR",
    "f": "HANDOFF",
}


def tree(agents):
    out = []
    seen = set()

    def visit(a, depth):
        if a["key"] in seen:
            return
        seen.add(a["key"])
        out.append((a, depth))
        for b in agents:
            if b.get("parent") == a["key"]:
                visit(b, depth + 1)

    for a in agents:
        if not a["sub"]:
            visit(a, 0)
    for a in agents:
        visit(a, 0)
    return out


def task(a, events):
    return next((e[2] for e in events if e[1] == "Task"), a.get("task", ""))


def handoff(a, events):
    files = list(dict.fromkeys(os.path.basename(e[3]) for e in events if e[3]))[:4]
    parts = ["Continue the work from " + a["name"] + " in " + a["project"] + "."]
    goal = task(a, events)
    if goal:
        parts.append("Task: " + goal[:160])
    if files:
        parts.append("Files: " + ", ".join(files)[:108])
    if a.get("last_msg"):
        parts.append("Last update: " + log.brief(a["last_msg"], 230))
    return log.brief(" ".join(parts), 540) + " "


def workspace(a):
    # Project-wide fallback, tracked files only. Do not execute a diff driver.
    try:
        with sp.Popen(
            [
                "git",
                "-c",
                "core.fsmonitor=false",
                "--no-pager",
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--no-color",
                "HEAD",
                "--",
                ".",
            ],
            cwd=a["cwd"],
            stdin=sp.DEVNULL,
            stdout=sp.PIPE,
            stderr=sp.DEVNULL,
        ) as p:
            # Stop reading at the display budget, even for giant generated files.
            deadline = time.monotonic() + 1.5
            out = bytearray()
            try:
                while len(out) <= 96000:
                    left = deadline - time.monotonic()
                    if left <= 0 or not select.select([p.stdout], [], [], left)[0]:
                        return ["Workspace diff timed out."]
                    chunk = os.read(p.stdout.fileno(), min(16384, 96001 - len(out)))
                    if not chunk:
                        break
                    out.extend(chunk)
                if len(out) > 96000:
                    return out[:96000].decode(errors="replace").splitlines() + [
                        "… Diff truncated at 96 KB."
                    ]
                if p.wait(timeout=max(0, deadline - time.monotonic())):
                    return ["Git diff unavailable. Check the repository and HEAD."]
                return out.decode(errors="replace").splitlines() or [
                    "No tracked changes under the project directory."
                ]
            finally:
                if p.poll() is None:
                    p.terminate()
    except (OSError, sp.SubprocessError):
        return ["Workspace diff unavailable."]


def wrap(s, width=76):
    return textwrap.wrap(
        safe(s.expandtabs(2)), width, replace_whitespace=False, drop_whitespace=False
    ) or [" "]


def label(a):
    return f"{a['name'][:14]} · {a['project'][:22]} · PID {a['pid']}"


class View:
    def __init__(self, mode, agents, current):
        self.mode = mode
        self.source = current
        self.phase = "select"
        self.index = 0
        self.offset = 0
        self.note = ""
        self.chosen = set()
        self.rows = []
        self.diff_project = False
        self.refresh = 0
        self.targets = [
            dict(a)
            for a in agents
            if not a["sub"]
            and not a["depart"]
            and not (mode == "f" and a["key"] == current["key"])
        ]
        self.members = tree(agents)
        self.index = (
            next(
                (
                    i
                    for i, (a, _) in enumerate(self.members)
                    if current and a["key"] == current["key"]
                ),
                0,
            )
            if mode == "l"
            else 0
        )
        self.tasks = {}
        self.results = []

    def refresh_rows(self, data, t):
        if self.mode == "l":
            old = self.members[self.index][0] if self.members else None
            self.members = tree(data["agents"])
            self.index = next(
                (
                    i
                    for i, (a, _) in enumerate(self.members)
                    if old and a["key"] == old["key"]
                ),
                min(self.index, max(0, len(self.members) - 1)),
            )
            for a, _ in self.members[self.index // 8 * 8 :][:8]:
                if self.tasks.get(a["key"], (None,))[0] != a["at"]:
                    self.tasks[a["key"]] = (a["at"], task(a, log.events(a)))
            return
        if self.mode == "x":
            self.rows = []
            for path, owners in data.get("conflicts", {}).items():
                self.rows.append((safe(path)[-75:], GOLD))
                self.rows.append(
                    (
                        " + ".join(
                            f"{n} ({k.split(':')[0]})" for k, n in owners.items()
                        )[:76],
                        WHITE,
                    )
                )
            self.offset = min(self.offset, max(0, len(self.rows) - 17))
            return
        if self.mode not in ("d", "t"):
            return
        a = next(
            (a for a in data["agents"] if a["identity"] == self.source["identity"]),
            self.source,
        )
        if self.mode == "t":
            self.rows = []
            for ts, kind, desc, path, diff in log.events(a):
                when = time.strftime("%H:%M:%S", time.localtime(ts or 0))
                self.rows.append(
                    (
                        f"{when}  {kind[:8]:8}  {safe(log.brief(desc, 56))}",
                        RED
                        if kind == "Failed"
                        else MINT
                        if kind in ("Task", "Edit", "Reply")
                        else WHITE,
                    )
                )
        else:
            body = []
            if self.diff_project:
                body = workspace(a)
            else:
                for ts, kind, desc, path, diff in log.events(a):
                    if not path or not diff:
                        continue
                    body.append(
                        "◆ "
                        + time.strftime("%H:%M", time.localtime(ts or 0))
                        + "  "
                        + os.path.relpath(path, a["cwd"])
                    )
                    body.extend(diff.splitlines()[:900])
                    if len(body) > 1400:
                        break
            self.rows = []
            for line in body:
                color = (
                    GREEN
                    if line.startswith("+")
                    else RED
                    if line.startswith("-")
                    else GOLD
                    if line.startswith(("◆", "@@", "diff "))
                    else WHITE
                )
                self.rows.extend((piece, color) for piece in wrap(line[:1800]))
        self.offset = min(self.offset, max(0, len(self.rows) - 17))

    def key(self, keys, data, ctrl):
        if keys.startswith(b"\x1b[<"):
            if self.phase != "select":
                return
            for k in re.findall(rb"\x1b\[<(64|65);[0-9]+;[0-9]+M", keys):
                self.key(b"j" if k == b"65" else b"k", data, ctrl)
            return
        if keys == b"\x1b":
            if self.phase == "review":
                self.phase = "compose"
            elif self.phase == "compose":
                self.phase = "select"
            else:
                ctrl.menu = None
            return
        if self.phase == "result":
            return
        if self.phase == "compose":
            if self.editor.feed(keys) == "copy":
                if len(self.editor.text) > 720:
                    self.note = "Shorten the message to 720 characters"
                elif self.editor.text.lstrip().startswith(("/", "!")):
                    self.note = "Use a normal message, not a command"
                else:
                    self.phase = "review"
                    self.note = ""
            else:
                self.note = self.editor.error or (
                    "Shorten the message to 720 characters"
                    if len(self.editor.text) > 720
                    else ""
                )
            return
        if self.phase == "review":
            if keys.lower() != b"y":
                return
            self.phase = "result"
            for item in self.selected:
                a = next(
                    (x for x in data["agents"] if records.same_target(x, item)),
                    None,
                )
                outcome = (
                    ctrl.dispatch(a, "reply", self.editor.text)
                    if a
                    else "Target changed"
                )
                self.results.append(
                    (label(item), "Submitted" if outcome == "ok" else outcome)
                )
            return
        if keys.lower() == b"w" and self.mode == "d":
            self.diff_project = not self.diff_project
            self.offset = self.refresh = 0
            return
        if keys in (b"\x1b[B", b"j", b"\t", b"\x1b[A", b"k", b"\x1b[Z"):
            step = 1 if keys in (b"\x1b[B", b"j", b"\t") else -1
            if self.mode in ("d", "t", "x"):
                self.offset = max(0, min(self.offset + 3 * step, len(self.rows) - 17))
            else:
                count = len(self.members) if self.mode == "l" else len(self.targets)
                self.index = (self.index + step) % max(1, count)
                self.refresh = 0
            return
        if self.mode == "l" and self.members and keys == b"\r":
            ctrl.selected = self.members[self.index][0]["key"]
            ctrl.menu = None
            return
        if self.mode not in ("o", "f") or not self.targets:
            return
        if keys == b" " and self.mode == "o":
            if self.index in self.chosen:
                self.chosen.remove(self.index)
            elif len(self.chosen) < 5:
                self.chosen.add(self.index)
            return
        if keys == b"\r":
            self.selected = [
                self.targets[i] for i in sorted(self.chosen or {self.index})
            ]
            self.editor = Draft(
                dict(agents=self.selected, speaker=self.selected[0]["key"])
            )
            if self.mode == "f":
                self.editor.text = handoff(self.source, log.events(self.source))
            self.phase = "compose"

    def draw(self, c, data, t):
        if t >= self.refresh:
            self.refresh_rows(data, t)
            self.refresh = t + 2
        c.big(4, 2, TITLES[self.mode], MINT)
        if self.mode in ("t", "d"):
            c.big(37, 2, label(self.source)[:53], WHITE)
        if self.mode in ("d", "t", "x"):
            hint = "↑ ↓ scroll   Esc back"
            if self.mode == "d":
                hint = (
                    (
                        "Project · all authors"
                        if self.diff_project
                        else "Reported patches"
                    )
                    + "   W switch   "
                    + hint
                )
            if self.mode == "x":
                hint = "Same file touched by multiple agents within 2 min   Esc back"
            c.big(4, 5, hint, GOLD)
            if not self.rows:
                c.big(
                    4,
                    10,
                    "No reported patches. W shows tracked Git changes."
                    if self.mode == "d"
                    else "No entries",
                    DIM,
                )
            for i, (line, color) in enumerate(
                self.rows[self.offset : self.offset + 17]
            ):
                c.big(4, 8 + i * 2, safe(line), color)
            if self.rows:
                c.big(
                    4,
                    43,
                    f"{self.offset + 1}–{min(self.offset + 17, len(self.rows))} / {len(self.rows)}",
                    GREEN,
                )
        elif self.mode == "l":
            c.big(4, 5, "↑ ↓ choose   Enter select   Esc back", GREEN)
            base = self.index // 8 * 8
            for i, (a, depth) in enumerate(self.members[base : base + 8]):
                marker = "> " if self.index == base + i else "  "
                title = ("  " * min(depth, 5) + "↳ " if depth else "") + label(a)
                c.big(
                    4,
                    8 + 4 * i,
                    marker + title[:58] + "   " + a["state"],
                    MINT if marker.strip() else WHITE,
                )
                c.big(
                    9,
                    10 + 4 * i,
                    safe(self.tasks.get(a["key"], (0, ""))[1] or a["msg"])[:71],
                    GREEN,
                )
            c.big(
                4,
                42,
                f"{len(self.members)} agents   {data.get('overlap', 0)} overlaps   X on main panel",
                GOLD,
            )
        elif self.phase == "select":
            c.big(
                4,
                5,
                "Space marks up to 5 targets · Enter compose"
                if self.mode == "o"
                else "Handoff from " + label(self.source),
                GOLD,
            )
            if not self.targets:
                c.big(4, 11, "No other lead session. Esc then N to start one.", WHITE)
            base = self.index // 10 * 10
            for i, a in enumerate(self.targets[base : base + 10]):
                j = i + base
                c.big(
                    4,
                    9 + i * 3,
                    ("> " if j == self.index else "  ")
                    + ("[x] " if j in self.chosen else "[ ] ")
                    + label(a)
                    + "  "
                    + a["state"],
                    MINT if j == self.index else WHITE,
                )
            c.big(4, 42, "↑ ↓ select   Enter continue   Esc cancel", GREEN)
        elif self.phase == "result":
            for i, (target, res) in enumerate(self.results):
                c.big(4, 6 + 4 * i, target, WHITE)
                c.big(4, 8 + 4 * i, res, GREEN if res == "Submitted" else GOLD)
            c.big(4, 42, "Esc back", GREEN)
        else:
            for i, a in enumerate(self.selected):
                c.big(4, 5 + i * 2, "To  " + label(a), GOLD)
            review = self.phase == "review"
            text = safe(self.editor.text) + ("" if review else "_")
            body = [text[j : j + 76] for j in range(0, len(text), 76)]
            for i, line in enumerate(body[-11:]):
                c.big(4, 16 + 2 * i, line, WHITE)
            c.big(
                4,
                40,
                self.note
                or (
                    "Y sends the text above to these recipients   Esc edit"
                    if review
                    else "Type or paste   Ctrl+U clear   Enter review   Esc back"
                ),
                MINT,
            )
        return c
