"""Read-only, local adapters for user-owned interactive CLI sessions."""

import re
import os, sqlite3, time
from pathlib import Path

HOME = Path.home()
CODEX = Path(os.environ.get("CODEX_HOME", HOME / ".codex"))
CLAUDE = Path(os.environ.get("CLAUDE_CONFIG_DIR", HOME / ".claude"))


def plain(s, n=190):
    # Terminal control sequences and multi-column characters cannot enter the grid.
    return " ".join(
        re.sub(r"[^ -~]", " ", str(s or "").encode("ascii", "replace").decode()).split()
    )[:n]


def message(text, limit=760):
    import unicodedata

    text = unicodedata.normalize("NFC", str(text or "")[:limit])
    return "".join(
        c for c in text.expandtabs(2) if c == chr(10) or c.isprintable()
    ).strip()[:limit]


def process(pid):
    d = Path("/proc") / str(pid)
    stat = (d / "stat").read_text().rsplit(")", 1)[1].split()
    return int(stat[1]), int(stat[19])


def parent_app(pid):
    for _ in range(10):
        if pid < 2:
            break
        if (Path("/proc") / str(pid) / "comm").read_text().strip() in (
            "claude",
            "claude-code",
        ):
            return pid
        pid = process(pid)[0]
    return 0


def has_terminal(d):
    for fd in ("0", "1", "2"):
        try:
            if os.readlink(d / "fd" / fd).startswith(("/dev/pts/", "/dev/tty")):
                return True
        except OSError:
            continue
    return False


def scan():
    found = {}
    now = time.time() - time.clock_gettime(time.CLOCK_BOOTTIME)
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            if d.stat().st_uid != os.getuid():
                continue
            cmd = (d / "comm").read_text().strip()
            if cmd not in ("codex", "claude", "claude-code"):
                continue
            pid = int(d.name)
            args = (d / "cmdline").read_bytes().split(b"\0")
            if len(args) > 1 and args[1] in (
                b"app-server",
                b"exec-server",
                b"sandbox",
                b"--chrome-native-host",
                b"--claude-in-chrome-mcp",
                b"--version",
                b"mcp",
                b"update",
                b"features",
                b"login",
                b"logout",
            ):
                continue
            if not has_terminal(d):
                continue
            pp, start = process(pid)
            cwd = os.readlink(d / "cwd")
            ancestors = [pid]
            for _ in range(16):
                if pp <= 1:
                    break
                ancestors.append(pp)
                try:
                    pp = process(pp)[0]
                except (OSError, ValueError, IndexError):
                    break
            # A rollout FD, when present, gives an unambiguous ID even with equal cwd.
            ids = []
            if b"resume" in args[:3]:
                ids.extend(
                    arg.decode()
                    for arg in args[1:5]
                    if re.fullmatch(
                        rb"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", arg
                    )
                )
            if cmd == "codex":
                for f in (d / "fd").iterdir():
                    try:
                        dest = os.readlink(f)
                    except OSError:
                        continue
                    if (
                        "/sessions/" in dest
                        and dest.endswith(".jsonl")
                        and "rollout-" in dest
                    ):
                        ids.append(dest[-42:-6])
            found[pid] = dict(
                pid=pid,
                start=start,
                when=now + start / os.sysconf("SC_CLK_TCK"),
                ancestors=ancestors,
                cwd=cwd,
                ids=ids,
                app="CODEX" if cmd == "codex" else "CLAUDE",
            )
        except (OSError, ValueError, IndexError):
            continue
    return {
        p: r
        for p, r in found.items()
        if not any(
            k in found and found[k]["app"] == r["app"] for k in r["ancestors"][1:]
        )
    }


def database(file):
    db = sqlite3.connect(file.as_uri() + "?mode=ro", uri=True, timeout=0.12)
    db.execute("pragma query_only=ON")
    return db


TOOLS = {
    "commandExecution": "Running a command",
    "fileChange": "Editing files",
    "webSearch": "Searching the web",
    "mcpToolCall": "Calling a tool",
    "collabAgentToolCall": "Coordinating agents",
    "imageGeneration": "Generating an image",
    "dynamicToolCall": "Calling a tool",
    "userMessage": "Working",
    "plan": "Planning",
}


def latest(db, sid):
    turn = db.execute(
        "SELECT turn_id,status,started_at,completed_at FROM thread_turns WHERE thread_id=? ORDER BY rollout_ordinal DESC LIMIT 1",
        (sid,),
    ).fetchone()
    if not turn:
        return None
    tid, status, start, end = turn
    # A status update and its next command may land in the same polling interval.
    # Only published assistant text and type metadata are selected.
    items = db.execute(
        """SELECT item_id,item_type,
        CASE WHEN item_type='agentMessage' AND coalesce(json_extract(item_json,'$.phase'),'final_answer') IN ('commentary','final_answer')
        THEN substr(json_extract(item_json,'$.text'),1,800) ELSE '' END,
        coalesce(completed_at_ms,created_at_ms)/1000.
        FROM thread_items WHERE thread_id=? AND turn_id=? AND item_type!='reasoning'
        ORDER BY rollout_ordinal DESC LIMIT 12""",
        (sid, tid),
    ).fetchall()
    iid, kind, msg, when = items[0] if items else ("", "", "", start)
    if status == "inProgress" and kind != "requestUserInput":
        for item in items:
            if (
                item[1] == "agentMessage"
                and item[2]
                and item[3]
                and item[3] >= time.time() - 6
            ):
                iid, kind, msg, when = item
                break
    if status == "completed" and not msg:
        iid, kind, msg, when = next(
            (it for it in items if it[1] == "agentMessage" and it[2]),
            items[0] if items else (iid, kind, msg, when),
        )
    if status == "completed":
        state, desc = "DONE", message(msg) or "Turn complete."
    elif status in ("interrupted", "failed"):
        state, desc = "ERROR" if status == "failed" else "IDLE", "Turn " + status + "."
    elif kind == "agentMessage" and msg:
        state, desc = "SPEAK", message(msg)
    elif kind == "requestUserInput":
        row = db.execute(
            "select json_extract(item_json,'$.questions[0].question') from thread_items where thread_id=? and turn_id=? and item_id=?",
            (sid, tid, iid),
        ).fetchone()
        state, desc = "INPUT", message(row[0] if row else "") or "A response is needed."
    else:
        state, desc = "WORK", TOOLS.get(kind, "Working")
    return (tid, status, iid), state, desc, end or when or start


def full_reply(sid, marker, excerpt):
    if len(excerpt) < 740:
        return excerpt
    from contextlib import closing

    try:
        with closing(database(CODEX / "thread_history_1.sqlite")) as db:
            row = db.execute(
                """SELECT substr(json_extract(item_json,'$.text'),1,32000)
              FROM thread_items WHERE thread_id=? AND turn_id=? AND item_id=?
              AND item_type='agentMessage' AND coalesce(json_extract(item_json,'$.phase'),'final_answer')
              IN ('commentary','final_answer')""",
                (sid, marker[0], marker[2]),
            ).fetchone()
            if row and row[0]:
                return message(row[0], 32000)
    except (OSError, sqlite3.Error):
        pass
    return excerpt


def tui_matches(roots, history, known):
    """Correlate shared app-server replies with the TUI that rendered them.

    Read only timing and process metadata. Ignore ambiguous timestamps, logs
    before process startup, worker threads and versions without this event.
    """
    from contextlib import closing

    starts = {f"pid:{r['pid']}": r for r in roots}
    matches = {}
    try:
        with closing(database(CODEX / "logs_2.sqlite")) as db:
            stamps = db.execute("""
                SELECT process_uuid,ts+ts_nanos/1e9 FROM (
                  SELECT process_uuid,ts,ts_nanos,target FROM logs
                  WHERE thread_id IS NULL ORDER BY id DESC LIMIT 4096
                ) WHERE target='codex_tui::app::agent_message_consolidation'
                ORDER BY 2 DESC
            """).fetchall()
        if not stamps:
            return {}
        replies = history.execute("""
            SELECT thread_id,completed_at_ms/1000. FROM (
              SELECT thread_id,completed_at_ms,item_type FROM thread_items
              ORDER BY rowid DESC LIMIT 2000
            ) WHERE item_type='agentMessage' AND completed_at_ms IS NOT NULL
        """).fetchall()
        for proc, stamp in stamps:
            r = starts.get((proc or "").rsplit(":", 1)[0])
            if not r or r["pid"] in matches or stamp < r["when"]:
                continue
            candidates = {sid for sid, at in replies if abs(stamp - at) <= 0.15}
            if len(candidates) == 1 and candidates <= known:
                matches[r["pid"]] = (candidates.pop(), stamp)
    except (OSError, sqlite3.Error, TypeError, ValueError):
        return {}
    return matches


def codex_events(procs, assign, subscribed):
    """Match separate lead processes first, then follow their real spawn edges."""
    import contextlib

    roots = [r for r in procs.values() if r["app"] == "CODEX"]
    if not roots:
        return []
    with (
        contextlib.closing(database(CODEX / "state_5.sqlite")) as meta,
        contextlib.closing(database(CODEX / "thread_history_1.sqlite")) as history,
    ):
        rows = list(
            meta.execute(
                """SELECT id,cwd,created_at_ms/1000.,updated_at_ms/1000. FROM threads WHERE archived=0 AND originator='codex-tui' AND thread_source='user' ORDER BY updated_at_ms DESC LIMIT 250"""
            )
        )
        projects = {sid: cwd for sid, cwd, _, _ in rows}
        rendered = tui_matches(roots, history, projects.keys())
        candidates = []
        for r in roots:
            p = r["pid"]
            for sid, cwd, created, updated in rows:
                observed, stamp = rendered.get(p, (None, 0))
                if observed and observed != sid:
                    continue
                if not observed and r["ids"] and sid not in r["ids"]:
                    continue
                if not (observed or r["ids"] or assign.get(p) == sid):
                    if cwd != r["cwd"] or updated < r["when"] - 3:
                        continue
                delta = abs(created - r["when"])
                score = (
                    int(bool(observed)),
                    stamp,
                    int(sid in r["ids"]),
                    int(assign.get(p) == sid),
                    int(delta < 30),
                    -delta if delta < 30 else updated,
                )
                candidates.append((score, p, sid))
        used = set()
        leads = {}
        for _, p, sid in sorted(candidates, reverse=True):
            if p not in leads and sid not in used:
                leads[p] = sid
                used.add(sid)
        events = []
        assign.clear()
        assign.update(leads)
        for p, sid in leads.items():
            procs[p]["project_dir"] = projects[sid]
            queue = [(sid, None, "CODEX")]
            for child, parent, role in queue:
                item = latest(history, child)
                if item:
                    marker, state, desc, stamp = item
                    if (
                        parent is None
                        or child in subscribed
                        or (
                            state in ("WORK", "SPEAK", "INPUT")
                            and stamp > time.time() - 86400
                        )
                        or stamp > time.time() - 6
                    ):
                        events.append(
                            (p, child, parent, role, marker, state, desc, stamp)
                        )
                for cid, nick, role_name in meta.execute(
                    """SELECT t.id,t.agent_nickname,t.agent_role FROM thread_spawn_edges e JOIN threads t ON t.id=e.child_thread_id WHERE e.parent_thread_id=? AND t.thread_source='subagent' AND t.archived=0 AND e.status='open'""",
                    (child,),
                ):
                    if cid not in used:
                        used.add(cid)
                        queue.append(
                            (
                                cid,
                                child,
                                plain(nick or role_name or "AGENT", 14).upper(),
                            )
                        )
        return events


def claude_event(data):
    kind = data.get("hook_event_name")
    sub = plain(data.get("agent_id"), 72)
    name = plain(data.get("agent_type") or "AGENT", 14).upper()
    if kind == "SubagentStart":
        state, msg = "WORK", "Agent started."
    elif kind == "SubagentStop":
        state, msg = (
            "DONE",
            message(data.get("last_assistant_message"), 32000) or "Task finished.",
        )
    elif kind == "Stop":
        state, msg = (
            "DONE",
            message(data.get("last_assistant_message"), 32000) or "Turn complete.",
        )
    elif kind == "PreToolUse" and data.get("tool_name") == "AskUserQuestion":
        questions = (data.get("tool_input") or {}).get("questions") or []
        msg = "\n".join(
            message(q.get("question"), 1000) for q in questions if isinstance(q, dict)
        )
        state, msg = "INPUT", msg.strip() or "Waiting for your input."
    elif kind == "PreToolUse":
        state, msg = "WORK", "Using " + plain(data.get("tool_name"), 32)
    elif kind == "PostToolUseFailure":
        state, msg = "ERROR", plain(data.get("tool_name"), 32) + " failed."
    elif kind == "UserPromptSubmit":
        state, msg = "WORK", "Working"
    elif kind == "Notification":
        if data.get("notification_type") not in (
            "permission_prompt",
            "elicitation_dialog",
        ):
            return
        state, msg = "INPUT", "Waiting for your input."
    elif kind == "SessionStart":
        state, msg = "IDLE", "Ready"
    else:
        return
    pid = parent_app(os.getppid())
    if pid:
        return {
            "op": "event",
            "sid": data.get("session_id", ""),
            "transcript": data.get(
                "agent_transcript_path" if sub else "transcript_path", ""
            ),
            "file": (data.get("tool_input") or {}).get("file_path", "")
            if kind == "PreToolUse"
            and data.get("tool_name") in ("Edit", "Write", "MultiEdit")
            else "",
            "task": message(data.get("prompt", ""), 160)
            if kind == "UserPromptSubmit"
            else "",
            "pid": pid,
            "sub": sub,
            "name": name,
            "state": state,
            "msg": msg,
        }
