"""Private, bounded session metadata and on-demand public conversation history."""

import json, re, time
from pathlib import Path
from contextlib import closing
from functools import lru_cache
import sources


def session_id(s):
    return (
        s
        if isinstance(s, str)
        and re.fullmatch(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", s)
        else ""
    )


def same_target(a, snapshot):
    return not a.get("depart") and all(
        a.get(key) == snapshot.get(key)
        for key in ("key", "identity", "pid", "start", "cwd", "app")
    )


def kitty_pid(proc):
    for p in proc.get("ancestors", []):
        try:
            if Path(f"/proc/{p}/comm").read_text().strip() == "kitty":
                return p
        except OSError:
            pass
    return 0


def logfile(a):
    sid = session_id(a.get("sid"))
    if not sid:
        return
    if a["app"] == "CLAUDE":
        path = Path(a.get("transcript", ""))
        root = (sources.CLAUDE / "projects").resolve()
        path = path.resolve()
        if path.is_relative_to(root):
            if a.get("sub"):
                worker = a["key"].partition(":")[2]
                if (
                    path.parent.name == "subagents"
                    and path.parent.parent.name == sid
                    and path.name == "agent-" + worker + ".jsonl"
                ):
                    return path
            elif path.name == sid + ".jsonl":
                return path
        return
    with closing(sources.database(sources.CODEX / "state_5.sqlite")) as db:
        row = db.execute(
            "select rollout_path from threads where id=?", (sid,)
        ).fetchone()
        if row and row[0]:
            path = Path(row[0]).resolve()
            if path.is_relative_to((sources.CODEX / "sessions").resolve()):
                return path


def tail(path, count):
    with path.open("rb") as f:
        f.seek(max(0, path.stat().st_size - count))
        return f.read(count).splitlines()


@lru_cache(maxsize=32)
def measure(path, size, stamp):
    for raw in reversed(tail(path, 1024 * 1024)):
        if b'"token_count"' not in raw[:160]:
            continue
        try:
            payload = json.loads(raw)["payload"]
            if payload["type"] != "token_count":
                continue
            info = payload["info"]
            cap = info["model_context_window"]
            used = info["last_token_usage"]["total_tokens"]
            if cap > 0 and used >= 0:
                return max(0, round(100 * (cap - used) / cap))
        except (ValueError, TypeError, KeyError):
            continue


def context(a):
    if a["app"] != "CODEX":
        return
    try:
        f = logfile(a)
        if f:
            s = f.stat()
            return measure(f, s.st_size, s.st_mtime_ns)
    except (OSError, ValueError, sources.sqlite3.Error):
        pass


def conversation(a):
    sid = session_id(a.get("sid"))
    if not sid:
        return []
    entries = []
    try:
        if a["app"] == "CODEX":
            with closing(
                sources.database(sources.CODEX / "thread_history_1.sqlite")
            ) as db:
                rows = db.execute(
                    """SELECT item_type, CASE WHEN item_type='userMessage'
                THEN json_extract(item_json,'$.content') ELSE substr(json_extract(item_json,'$.text'),1,32000) END
                FROM thread_items WHERE thread_id=? AND (item_type='userMessage' OR
                (item_type='agentMessage' AND coalesce(json_extract(item_json,'$.phase'),'final_answer') IN ('commentary','final_answer')))
                ORDER BY rollout_ordinal DESC LIMIT 80""",
                    (sid,),
                )
                for kind, body in rows:
                    if kind == "userMessage":
                        body = text_blocks(json.loads(body or "[]"))
                    if body:
                        entries.append(entry(a, body, kind == "userMessage"))
        else:
            f = logfile(a)
            if not f:
                return []
            for line in reversed(tail(f, 4 * 1024 * 1024)):
                if len(entries) >= 80:
                    break
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(obj, dict) or not isinstance(
                    obj.get("message"), dict
                ):
                    continue
                role = obj.get("type")
                if role not in ("assistant", "user") or obj.get("isMeta"):
                    continue
                body = text_blocks(obj.get("message", {}).get("content"))
                if body:
                    entries.append(entry(a, body, role == "user"))
    except (OSError, ValueError, TypeError, sources.sqlite3.Error):
        pass
    return entries


def text_blocks(blocks):
    if isinstance(blocks, str):
        return blocks
    return "\n".join(
        b.get("text", "")
        for b in (blocks or [])
        if isinstance(b, dict) and b.get("type") == "text"
    )


def entry(a, body, user):
    return dict(
        key=a["key"],
        identity=a["identity"],
        project=a["project"],
        name="YOU" if user else a["name"],
        msg=sources.message(body, 32000),
        state="PROMPT" if user else "REPLY",
    )


class Inbox:
    def __init__(self, path):
        self.styles = {}
        self.path = path
        self.pending = {}
        self.recent = []
        self.names = {}
        if path is None:
            return
        try:
            obj = json.loads(path.read_text())

            def valid(entry, fields):
                return isinstance(entry, dict) and all(
                    isinstance(entry.get(k), str) for k in fields
                )

            def mapping(key):
                return obj[key] if isinstance(obj.get(key), dict) else {}

            if not isinstance(obj, dict):
                return
            self.pending = {
                k: v
                for k, v in mapping("pending").items()
                if valid(v, ("name", "identity", "project", "state"))
                and v["identity"] == k
                and v["state"] in ("INPUT", "ERROR")
                and isinstance(v.get("at"), (int, float))
            }
            if isinstance(obj.get("recent"), list):
                self.recent = [
                    v
                    for v in obj["recent"]
                    if valid(v, ("app", "name", "project", "cwd", "sid"))
                    and session_id(v["sid"])
                    and v["app"] in ("CLAUDE", "CODEX")
                ][:12]
            self.names = {
                k: sources.plain(v, 14)
                for k, v in mapping("names").items()
                if isinstance(v, str)
            }
            self.styles = {k: v for k, v in mapping("styles").items() if type(v) is int}
        except (ValueError, OSError, KeyError, TypeError):
            return

    def save(self):
        if self.path is None:
            return
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                dict(
                    pending=self.pending,
                    recent=self.recent,
                    names=self.names,
                    styles=self.styles,
                )
            )
        )
        tmp.chmod(0o600)
        tmp.replace(self.path)

    def remember(self, a):
        sid = session_id(a.get("sid"))
        if not sid or a["sub"]:
            return
        item = {k: a[k] for k in ("app", "name", "cwd", "sid", "project")}
        self.recent = ([item] + [e for e in self.recent if e["sid"] != sid])[:12]
        self.save()

    def event(self, a):
        ident = a["identity"]
        if a["state"] in ("INPUT", "ERROR"):
            self.pending[ident] = dict(
                identity=ident,
                name=a["name"],
                state=a["state"],
                project=a["project"],
                at=time.time(),
            )
            self.save()
        elif ident in self.pending and a["state"] in ("WORK", "IDLE", "DONE", "SPEAK"):
            self.ack(ident)

    def ack(self, ident):
        if self.pending.pop(ident, None):
            self.save()
