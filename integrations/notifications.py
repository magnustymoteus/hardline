"""Only replace known CLI completion banners when Hardline is live."""

import json
import os
import time
from pathlib import Path


def completion(title, body):
    for line in (title.strip(), body.strip()):
        candidate = line.casefold().rstrip(".")
        if candidate in (
            "agent turn complete",
            "codex: agent turn complete",
            "codex finished",
            "codex turn complete",
        ):
            return "CODEX"
        if candidate in (
            "claude is waiting for your input",
            "claude code is waiting for your input",
            "claude code finished",
        ):
            return "CLAUDE"
    return None


def main(cmd):
    try:
        app = completion(cmd.title, cmd.body)
        if not app:
            return False
        path = Path(os.environ["XDG_RUNTIME_DIR"]) / "hardline"
        if any(
            time.time() - (path / f).stat().st_mtime > 4
            for f in ("live", "tracked.json")
        ):
            return False
        from kitty.fast_data_types import get_boss

        win = get_boss().window_id_map.get(cmd.channel_id)
        if not win:
            return False
        tracked = json.loads((path / "tracked.json").read_text())
        return any(
            tracked.get(str(p["pid"])) == app for p in win.child.foreground_processes
        )
    except Exception:
        return False
