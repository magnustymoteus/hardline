"""Local controls for the expanded Hardline view."""

import os
import shutil
import records
import mission
from captions import parser
from pathlib import Path
import subprocess as sp
from time import monotonic
from captions import paint, safe, lines
from effects import activity
from face import reader, MINT, WHITE, GREEN, GOLD, RED, DIM, tone
from reply import Draft

PRIORITY = {"INPUT": 0, "ERROR": 1, "DONE": 2, "SPEAK": 3, "WORK": 4}
ACTIONS = [
    ("n", "New"),
    ("Tab", "Next"),
    ("Enter", "Open"),
    ("r", "Reply"),
    ("h", "History"),
    ("c", "Copy"),
    ("m", "Mute"),
]


def rank(a):
    return (
        a.get("muted", False),
        0 if a.get("question") else PRIORITY.get(a["state"], 5),
        -a["at"],
        a["key"],
    )


def launch(app, directory, sid=None):
    if app not in ("codex", "claude"):
        raise ValueError("Choose Codex or Claude")
    path = Path(directory).expanduser().resolve(strict=True)
    if not path.is_dir() or not os.access(path, os.X_OK):
        raise ValueError("Choose an accessible directory")
    exe = shutil.which(app) or Path.home() / ".local/bin" / app
    if not os.access(exe, os.X_OK):
        raise ValueError("CLI is unavailable")
    args = ["kitty", "--directory", str(path), "-e", str(exe)]
    if sid:
        if not records.session_id(sid):
            raise ValueError("Invalid session")
        args.extend(["resume" if app == "codex" else "--resume", sid])
    sp.Popen(
        args,
        stdin=sp.DEVNULL,
        stdout=sp.DEVNULL,
        stderr=sp.DEVNULL,
        start_new_session=True,
    )


class Controls:
    def __init__(self):
        self.agents = []
        self.current = None
        self.focused = False
        self.menu = None
        self.conversation = None
        self.notifications = None
        self.line = 0
        self.block = 0
        self.selected = None
        self.history = None
        self.new = None
        self.note = ""
        self.note_until = 0
        self.path = None
        self.hover_at = None
        self.reading = None
        self.offset = 0

    def hover(self, inside, now):
        if (
            self.menu
            or not inside
            or self.new is not None
            or self.history is not None
            or not self.current
        ):
            self.reading = self.hover_at = None
            self.offset = 0
        elif self.hover_at is None:
            self.hover_at = now
        elif now - self.hover_at >= 0.32 and self.reading is None:
            self.reading = dict(
                self.current, last_msg=self.current.get("last_msg", self.current["msg"])
            )

    def scroll(self, step):
        total = len(lines(self.reading["last_msg"], 77, 32000))
        self.offset = max(0, min(self.offset + step * 3, total - 20))

    def sync(self, data):
        agents = sorted(data["agents"], key=rank)
        current = next((a for a in agents if a["key"] == self.selected), None)
        if current is None:
            current = agents[0] if agents else None
            self.selected = current["key"] if current else None
        if self.reading and (
            not current or not records.same_target(current, self.reading)
        ):
            self.reading = self.hover_at = None
            self.offset = 0
        self.current = current
        self.agents = agents
        self.entries = (
            self.conversation
            if self.conversation is not None
            else self.notifications
            if self.notifications is not None
            else data.get("history", [])
        )
        if self.history is not None:
            self.history = min(self.history, max(0, len(self.entries) - 1))

    def status(self, text):
        self.note = text
        self.note_until = monotonic() + 2

    def open_menu(self, kind, data):
        self.menu = kind
        self.index = 0
        self.reading = self.hover_at = None
        self.target = dict(self.current) if self.current else None
        self.options = []
        if kind == "a":
            self.options = list(data.get("pending", []))
        elif kind == "g":
            self.options = ["Rename", "Interrupt", "Close", "Resume a previous session"]
            if not self.target:
                self.options = self.options[-1:]
        elif kind == "resume":
            active = {a.get("sid") for a in self.agents}
            self.options = [a for a in data.get("recent", []) if a["sid"] not in active]

    def menu_key(self, keys, data, send):
        if self.menu == "mission":
            self.view.key(keys, data, self)
            return
        if keys == b"\x1b" or self.menu == "?":
            self.menu = None
            return
        if self.menu == "rename":
            if self.editor.feed(keys) == "copy":
                send(
                    op="rename",
                    key=self.target["key"],
                    identity=self.target["identity"],
                    name=self.editor.text,
                )
                self.menu = None
            return
        if self.menu == "confirm":
            if keys.lower() == b"y":
                if self.operation == "resume":
                    if any(
                        x.get("sid") == self.target["sid"] and not x["depart"]
                        for x in data["agents"]
                    ):
                        self.status("Session already running")
                        self.menu = None
                        return
                    try:
                        launch(
                            self.target["app"].lower(),
                            self.target["cwd"],
                            self.target["sid"],
                        )
                        send(op="dismiss")
                    except (ValueError, OSError, RuntimeError):
                        self.status("Could not resume session")
                else:
                    current = next(
                        (
                            x
                            for x in data["agents"]
                            if records.same_target(x, self.target)
                        ),
                        None,
                    )
                    result = (
                        self.dispatch(current, self.operation)
                        if current
                        else "Session changed"
                    )
                    self.status("Request sent" if result == "ok" else result)
                self.menu = None
            elif keys.lower() == b"n":
                self.menu = None
            return
        if not self.options:
            return
        if keys in (b"\x1b[B", b"j", b"\t", b"\x1b[A", b"k", b"\x1b[Z"):
            self.index = (
                self.index + (1 if keys in (b"\x1b[B", b"j", b"\t") else -1)
            ) % len(self.options)
            return
        item = self.options[self.index]
        if self.menu == "a" and keys.lower() == b"d":
            send(op="ack", identity=item["identity"])
            self.options.pop(self.index)
            self.index = max(0, self.index - 1)
            return
        if keys != b"\r":
            return
        if self.menu == "a":
            current = next(
                (x for x in data["agents"] if x.get("identity") == item["identity"]),
                None,
            )
            if current:
                send(op="focus", key=current["key"])
                send(op="dismiss")
            else:
                self.status("Session closed. D dismisses.")
            return
        if self.menu == "g":
            if item == "Resume a previous session":
                self.open_menu("resume", data)
                return
            if item == "Rename":
                self.editor = Draft(
                    dict(agents=[self.target], speaker=self.target["key"])
                )
                self.menu = "rename"
                return
            self.operation = item.lower()
        elif self.menu == "resume":
            self.operation = "resume"
            self.target = item
        self.menu = "confirm"

    def draw_menu(self, c, now):
        if self.menu == "?":
            c.big(4, 2, "HARDLINE    /    SHORTCUTS", MINT)
            for i, (key, hint) in enumerate(
                [
                    ("Tab / Shift+Tab", "Next / previous agent"),
                    ("Enter", "Focus terminal"),
                    ("R", "Reply · Enter sends · Ctrl+Y copies"),
                    ("N", "Start Codex or Claude Code"),
                    ("A", "Attention queue · D dismisses item"),
                    ("G", "Rename, interrupt, close or resume"),
                    ("V / H", "Conversation / recent notifications"),
                    ("↑ ↓ / J K", "Browse messages / scroll text"),
                    ("C / B", "Copy message / cycle through code blocks"),
                    ("M", "Mute or unmute agent"),
                    ("L / T", "Mission Control / timeline"),
                    ("D / X", "Live diff / file overlaps"),
                    ("O / F", "Operator / handoff"),
                    ("P", "Cycle portrait"),
                    ("Esc", "Back or close panel"),
                    ("Super+Alt+A", "Open, refocus or close"),
                    ("Super+Alt+H", "Pause or resume tracking"),
                ]
            ):
                c.big(4, 6 + i * 2, key, GOLD)
                c.big(40, 6 + i * 2, hint, WHITE)
            return c
        title = {
            "a": "NEEDS ATTENTION",
            "g": "MANAGE",
            "rename": "RENAME",
            "confirm": "CONFIRM",
            "resume": "RESUME",
        }[self.menu]
        c.big(4, 2, title + "    Esc back", MINT)
        if self.target and self.menu not in ("a", "resume"):
            a = self.target
            c.big(4, 6, f"{a['name']}   {safe(a['cwd'])[-50:]}", WHITE)
        if self.menu == "rename":
            c.big(4, 11, safe(self.editor.text[:14]) + "_", GOLD)
            c.big(4, 15, self.editor.error or "Enter saves up to 14 characters", GREEN)
        elif self.menu == "confirm":
            c.big(
                4,
                12,
                self.operation.title() + " this session?  [Y] yes   [N] cancel",
                GOLD,
            )
        else:
            c.big(
                4,
                9,
                "↑ ↓ select   Enter open"
                + ("    D dismiss" if self.menu == "a" else ""),
                GREEN,
            )
            if not self.options:
                c.big(
                    4,
                    14,
                    "Nothing pending" if self.menu == "a" else "No closed sessions",
                    DIM,
                )
            base = self.index // 9 * 9
            for i, item in enumerate(self.options[base : base + 9]):
                active = i + base == self.index
                text = (
                    item
                    if isinstance(item, str)
                    else f"{item['name']:<15} {item['project'][:24]:<25} {item.get('state', item.get('sid', '')[:8])}"
                )
                c.big(
                    4,
                    13 + i * 3,
                    ("> " if active else "  ") + text,
                    MINT if active else WHITE,
                )
        if now < self.note_until:
            c.big(4, 42, self.note, GOLD)
        return c

    def action(self, key, data, send):
        self.sync(data)
        a = self.current
        if key == "p" and a:
            send(op="portrait", key=a["key"])
            return
        if key in mission.TITLES:
            if key in ("t", "d", "f") and not a:
                self.status("Select a session first")
                return
            self.menu = "mission"
            self.view = mission.View(key, self.agents, a)
            return
        if key in ("a", "g", "?"):
            self.open_menu(key, data)
            return
        if key == "v" and a:
            self.conversation = records.conversation(a)
            if not self.conversation:
                self.conversation = [
                    e
                    for e in data["history"]
                    if e["key"] == a["key"] and e.get("identity") == a["identity"]
                ]
            self.history = self.line = self.block = 0
            return
        if self.history is not None and self.entries and key in ("j", "k"):
            total = len(lines(self.entries[self.history]["msg"], 77, 32000))
            self.line = max(0, min(self.line + (4 if key == "j" else -4), total - 14))
            return
        if self.history is not None and key in ("r", "open", "m"):
            e = self.entries[self.history] if self.entries else None
            a = next(
                (
                    v
                    for v in self.agents
                    if e
                    and v["key"] == e["key"]
                    and v["identity"] == e.get("identity")
                    and not v["depart"]
                ),
                None,
            )
            if not a:
                self.status("Session closed")
                return
        if key in ("c", "b") and self.reading:
            a = self.reading
        if key == "esc":
            if self.new is not None:
                self.new = None
            elif self.history is not None:
                self.history = self.conversation = self.notifications = None
            else:
                send(op="dismiss")
        elif key == "n":
            self.new = ""
            self.path = Draft(dict(agents=[a or {"key": ""}], speaker=""))
            self.path.text = a["cwd"] if a else data["directory"]
        elif key == "h":
            self.conversation = None
            self.line = self.block = 0
            self.history = 0 if self.history is None else None
            self.notifications = (
                list(data.get("history", [])) if self.history is not None else None
            )
        elif key in ("next", "prev"):
            self.reading = self.hover_at = None
            self.line = self.block = 0
            delta = 1 if key == "next" else -1
            if self.history is not None:
                self.history = max(0, min(self.history + delta, len(self.entries) - 1))
            elif a:
                self.selected = self.agents[
                    (self.agents.index(a) + delta) % len(self.agents)
                ]["key"]
        elif key in ("c", "b"):
            text = (
                (self.entries[self.history]["msg"] if self.entries else "")
                if self.history is not None
                else (a.get("last_msg", a["msg"]) if a else "")
            )
            copied = "Copied"
            if key == "b":
                blocks = [
                    t.content
                    for t in parser.parse(text)
                    if t.type in ("code_block", "fence")
                ]
                if not blocks:
                    self.status("No code block")
                    return
                self.block %= len(blocks)
                text = blocks[self.block]
                self.block += 1
                copied = f"Copied code {self.block}/{len(blocks)}"
            if text:
                try:
                    sp.run(
                        ["wl-copy"],
                        input=text.encode(),
                        check=True,
                        timeout=2,
                        stdout=sp.DEVNULL,
                        stderr=sp.DEVNULL,
                    )
                    self.status(copied)
                except (OSError, sp.SubprocessError):
                    self.status("Copy failed")
        elif a and key == "m":
            send(op="mute", key=a["key"])
        elif a and key == "open":
            send(op="focus", key=a["key"])
            send(op="dismiss")
        elif a and key == "r":
            return Draft(dict(data, speaker=a["key"]))

    def new_key(self, keys, send):
        if keys == b"\x1b":
            self.new = None
        elif not self.new:
            self.new = {b"1": "codex", b"2": "claude"}.get(keys, "")
        elif self.path.feed(keys) == "copy":
            try:
                launch(self.new, self.path.text)
            except (OSError, ValueError, RuntimeError):
                self.status("Check directory or CLI")
                return
            self.new = None
            send(op="dismiss")

    def draw(self, c, data, now, show):
        self.sync(data)
        w, h = c.w, c.h
        c.hits.clear()
        c.line(0)
        c.line(h - 1)
        if not self.reading:
            c.put(3, 0, " HARDLINE ", MINT)
        c.big(w - 9, 1, "[X]", MINT)
        c.big(
            115,
            0,
            " KEYS ON " if self.focused else " SUPER+ALT+A ",
            MINT if self.focused else GOLD,
        )
        c.hits.append((w - 11, 0, w - 1, 2, "dismiss"))
        a = self.current
        if self.menu == "mission":
            return self.view.draw(c, data, now)
        if self.menu:
            return self.draw_menu(c, now)
        if self.new is not None:
            c.big(5, 3, "NEW AGENT", MINT)
            c.big(
                5,
                7,
                "[1] Codex    [2] Claude Code"
                if not self.new
                else self.new.upper() + "  /  PROJECT",
                WHITE,
            )
            if self.new:
                c.big(5, 11, safe(self.path.text)[-46:] + "_", GOLD)
                c.big(
                    5,
                    15,
                    self.path.error or "Enter launch   Ctrl+U clear   Esc back",
                    GREEN,
                )
            else:
                c.big(5, 11, "Choose 1 or 2   Esc back", GREEN)
            if now < self.note_until:
                c.big(5, 18, self.note, RED)
            return c
        if self.history is not None:
            c.big(
                4,
                2,
                ("CHAT" if self.conversation is not None else "HISTORY")
                + "  ↑ ↓ messages   J K scroll   B code   C copy   Esc back",
                MINT,
            )
            if self.entries:
                e = self.entries[self.history]
                c.big(
                    4,
                    6,
                    f"{self.history + 1}/{len(self.entries)}   {e['name']}   {e['project']}   {e['state']}",
                    GOLD,
                )
                paint(c, e["msg"], 4, 10, 77, 14, 2, offset=self.line)
            else:
                c.big(4, 7, "No recent messages", DIM)
        elif self.reading:
            return reader(c, self.reading["last_msg"], self.offset)
        elif a:
            show(a)
            c.big(
                53,
                2,
                a["name"]
                + "   "
                + safe(a["cwd"].replace(str(Path.home()), "~", 1))[-30:],
                MINT,
            )
            paint(c, a.get("last_msg", a["msg"]), 53, 5, 53, 11, 2)
            c.big(
                3, 27, "Muted" if a.get("muted") else activity(a).title(), tone(a, now)
            )
            if a.get("run_since"):
                elapsed = int(now - a["run_since"])
                wait = now - a["progress"] > 90
                c.big(
                    53,
                    27,
                    f"{elapsed // 60}:{elapsed % 60:02}"
                    + ("  No update >90s" if wait else ""),
                    GOLD if wait else GREEN,
                )
            if a.get("context") is not None:
                c.big(103, 27, f"~{a['context']}% ctx left", GREEN)
            c.line(30)
            page = self.agents.index(a) // 8
            c.big(134, 27, f"{self.agents.index(a) + 1}/{len(self.agents)}", MINT)
            for i, b in enumerate(self.agents[page * 8 : page * 8 + 8]):
                y = 32 + 2 * (i % 4)
                x = 3 + (i // 4) * 80
                mark = ">" if b is a else " "
                name = ("↳ " if b["sub"] else "") + b["name"]
                state = (
                    "MUTED"
                    if b.get("muted")
                    else "? ASK"
                    if b.get("question")
                    else b["state"]
                )
                c.big(
                    x,
                    y,
                    f"{mark} {name[:11]:11} {b['project'][:16]:16} {state:5}",
                    MINT if b is a else tone(b, now),
                )
                c.hits.append((x, y, x + 76, y + 1, "select:" + b["key"]))

        else:
            c.big(5, 5, "No agents running", WHITE)
            c.big(5, 9, "Press N to start Codex or Claude Code", MINT)
        count = len(data.get("pending", []))
        if self.history is None and not self.reading:
            conflicts = data.get("overlap", 0)
            for x, key, label in [
                (3, "l", "[L] Mission"),
                (30, "t", "[T] Timeline"),
                (58, "d", "[D] Diff"),
                (78, "x", f"[X] Clash {conflicts}"),
                (105, "o", "[O] Ops"),
                (124, "f", "[F] Handoff"),
            ]:
                c.big(x, 29, label, RED if key == "x" and conflicts else GREEN)
                c.hits.insert(0, (x, 29, x + len(label) * 2, 30, "cmd:" + key))
        if self.history is None and not self.reading:
            for x, key, label in [
                (3, "a", f"[A] Inbox {count}"),
                (35, "g", "[G] Manage"),
                (63, "v", "[V] Chat"),
                (89, "b", "[B] Copy code"),
                (121, "?", "[?] Keys"),
                (140, "p", "[P] Face"),
            ]:
                c.big(x, 40, label, GOLD if key == "a" and count else GREEN)
                c.hits.append((x, 40, x + len(label) * 2, 41, "cmd:" + key))

        x = 3
        for key, label in ACTIONS:
            if key == "m" and a and a.get("muted"):
                label = "Unmute"
            text = f"[{key.upper()}] {label}"
            c.big(x, 43, text, GREEN)
            c.hits.append(
                (
                    x,
                    43,
                    x + 2 * len(text) - 1,
                    44,
                    "cmd:" + {"Tab": "next", "Enter": "open"}.get(key, key),
                )
            )
            x += 2 * (len(text) + 1)
        if now < self.note_until:
            c.big(
                4,
                38 if self.history is not None or self.reading else 25,
                self.note,
                GOLD,
            )
        return c
