"""One-shot Kitty kitten for an explicitly selected, foreground CLI."""

import json
import os
from pathlib import Path
import socket
import struct
import time


def main(args):
    pass


def address(pid):
    return str(Path(os.environ["XDG_RUNTIME_DIR"]) / "hardline" / f"command-{pid}.sock")


def peer(sock):
    pid, uid, _ = struct.unpack(
        "3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
    )
    if uid != os.getuid():
        raise ValueError("Wrong user")
    return pid


def valid_process(a):
    pid = int(a["pid"])
    base = Path("/proc") / str(pid)
    stat = (base / "stat").read_text().rsplit(")", 1)[1].split()
    return (
        base.stat().st_uid == os.getuid()
        and int(stat[19]) == a["start"]
        and (base / "comm").read_text().strip()
        in {"CODEX": ("codex",), "CLAUDE": ("claude", "claude-code")}[a["app"]]
        and int(stat[2]) == int(stat[5])
        and int(stat[5]) > 0
    )


def deliver(boss, d):
    if d["op"] == "probe":
        return "available"
    if time.monotonic() - d["time"] > 1 or not valid_process(d):
        return "Session changed"
    targets = [
        w
        for w in boss.window_id_map.values()
        if not w.destroyed
        and any(p["pid"] == d["pid"] for p in w.child.foreground_processes)
    ]
    if len(targets) != 1:
        return "Cannot verify terminal"
    w = targets[0]
    if not w.screen.in_bracketed_paste_mode:
        return "Terminal not ready"
    if os.tcgetpgrp(w.child.child_fd) != os.getpgid(d["pid"]):
        return "CLI not foreground"
    if d["op"] == "interrupt":
        w.write_to_child(b"\x1b")
    elif d["op"] in ("reply", "close"):
        text = d.get("text", "")
        if d["op"] == "reply" and (
            not text.strip()
            or len(text) > 1000
            or not text.isprintable()
            or text.lstrip().startswith(("/", "!"))
        ):
            return "Use terminal for commands"
        # Require the CLI prompt on its cursor row. Never interact with an approval menu.
        cursor = w.screen.cursor
        line = str(w.screen.line(cursor.y))
        prefix = line[: cursor.x].strip()
        if prefix not in ("›", "❯", ">") or any(
            word in line.casefold()
            for word in ("approve", "permission", "allow once", "yes, proceed")
        ):
            return "Check CLI prompt first"
        if d["op"] == "close":
            w.write_to_child(b"\x04")
        else:
            w.paste_text(text)
            w.write_to_child(b"\r")
    else:
        return "Unknown action"
    return "ok"


def handle_result(args, answer, target_window_id, boss):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as conn:
            conn.settimeout(0.18)
            conn.connect(address(os.getpid()))
            source = peer(conn)
            argv = (Path("/proc") / str(source) / "cmdline").read_bytes().split(b"\0")
            if (
                len(argv) < 3
                or argv[1]
                != os.fsencode(Path.home() / ".local/share/hardline/src/hardline")
                or argv[2] != b"ui"
            ):
                return
            conn.sendall(deliver(boss, json.loads(conn.recv(8192))).encode())
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError):
        return


handle_result.no_ui = True


def request(a, op, readctl, ctl, text=""):
    if a.get("sub"):
        return "Select the parent agent"
    if op != "probe" and a.get("state") == "INPUT":
        return "Answer prompts in terminal"
    if op == "close" and a["state"] in ("WORK", "SPEAK"):
        return "Interrupt active work first"
    try:
        if not valid_process(a):
            return "Session changed"
        pid = a["kitty_pid"]
        if (
            not pid
            or (Path("/proc") / str(pid) / "comm").read_text().strip() != "kitty"
        ):
            return "Requires Kitty"
        wins = [
            w for w in readctl("clients") if w.get("mapped") and w.get("pid") == pid
        ]
        if not wins:
            return "Terminal unavailable"
        addr = wins[0]["address"]
        if not addr.startswith("0x") or not all(
            c in "0123456789abcdefABCDEF" for c in addr[2:]
        ):
            return "Invalid window"
        data = {k: a[k] for k in ("pid", "start", "app")}
        data.update(op=op, text=text, time=time.monotonic())
        path = address(pid)
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
            listener.bind(path)
            try:
                listener.listen(1)
                listener.settimeout(0.7)
                ctl(
                    "eval",
                    'local w=hl.get_window("address:'
                    + addr
                    + '"); if w then hl.dispatch(hl.dsp.send_shortcut({window=w,mods="CTRL SHIFT ALT",key="F12"})) end',
                )
                conn, _ = listener.accept()
                with conn:
                    conn.settimeout(0.4)
                    if peer(conn) != pid:
                        return "Unexpected terminal"
                    conn.sendall(json.dumps(data, ensure_ascii=False).encode())
                    return conn.recv(200).decode() or "Delivery unconfirmed"
            finally:
                Path(path).unlink(missing_ok=True)
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        return "Unavailable. Ctrl+Y to copy"
