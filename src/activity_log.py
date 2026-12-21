"""Bounded local action summaries and attributed patches. No tool output or reasoning."""

from contextlib import closing
from datetime import datetime
import difflib, json, os, re, sqlite3, time
import records, sources


def path_for(a, name):
    if not name or not isinstance(name, str) or "\0" in name:
        return ""
    return os.path.realpath(os.path.join(a["cwd"], name))


def brief(text, n=110):
    return " ".join(sources.message(text, n * 3).split())[:n]


def command(cmd):
    # Avoid exposing command arguments (tokens, environment values, payloads).
    cmd = re.sub(r'^.*?/(?:zsh|bash|sh) -[a-z]+ [\'"]?', "", str(cmd), count=1)
    # Later lines can be heredoc content, including credentials or source.
    first = cmd.partition("\n")[0]
    m = re.match(r"\s*(?:[\w/.-]*/)?([a-zA-Z0-9_.+-]+)(?:\s|$)", first)
    return "Run " + (m[1] if m else "command")


def codex(a):
    with closing(sources.database(sources.CODEX / "thread_history_1.sqlite")) as db:
        rows = db.execute(
            """SELECT coalesce(completed_at_ms,started_at_ms,created_at_ms)/1000.,item_type,
          CASE item_type WHEN 'commandExecution' THEN json_array(substr(json_extract(item_json,'$.command'),1,400),json_extract(item_json,'$.exitCode'),json_extract(item_json,'$.status'))
          WHEN 'fileChange' THEN json_array(json_extract(item_json,'$.changes'),json_extract(item_json,'$.status'))
          WHEN 'userMessage' THEN json_extract(item_json,'$.content')
          WHEN 'agentMessage' THEN json_array(substr(json_extract(item_json,'$.text'),1,160),json_extract(item_json,'$.phase'))
          WHEN 'mcpToolCall' THEN json_array(json_extract(item_json,'$.tool'),json_extract(item_json,'$.status'))
          WHEN 'subAgentActivity' THEN json_array(json_extract(item_json,'$.kind'))
          ELSE '[]' END FROM thread_items WHERE thread_id=? AND item_type IN
          ('commandExecution','fileChange','userMessage','agentMessage','mcpToolCall','subAgentActivity','webSearch','contextCompaction','plan')
          ORDER BY rollout_ordinal DESC LIMIT 100""",
            (a["sid"],),
        )
        for at, kind, raw in rows:
            v = json.loads(raw or "[]")
            if kind == "fileChange":
                for change in (v[0] or [])[:32]:
                    path = path_for(a, change.get("path"))
                    if not path:
                        continue
                    action = (change.get("kind") or {}).get("type", "edit")
                    diff = change.get("diff") or ""
                    if action in ("add", "delete"):
                        prefix = "+" if action == "add" else "-"
                        diff = "\n".join(prefix + l for l in diff[:64000].splitlines())
                    yield (
                        at,
                        "Edit",
                        action
                        + " "
                        + os.path.basename(path)
                        + " · "
                        + str(v[1] or "pending"),
                        path if v[1] != "failed" else "",
                        diff[:64000],
                    )
                continue
            if kind == "userMessage":
                label, desc = "Task", records.text_blocks(v)
            elif kind == "agentMessage":
                if v[1] not in ("commentary", "final_answer", None):
                    continue
                label, desc = "Reply", v[0]
            elif kind == "commandExecution":
                label = "Failed" if v[1] not in (0, None) else "Shell"
                desc = command(v[0]) + (
                    " · exit " + str(v[1]) if v[1] is not None else " · " + str(v[2])
                )
            elif kind == "mcpToolCall":
                label, desc = "Tool", str(v[0]) + " · " + str(v[1])
            elif kind == "subAgentActivity":
                label, desc = "Worker", str(v[0])
            else:
                label, desc = "Activity", sources.TOOLS.get(kind, "Context compacted")
            if desc:
                yield (at, label, brief(desc), "", "")


def claude(a):
    f = records.logfile(a)
    if not f:
        return
    results = {}
    for raw in reversed(records.tail(f, 4 * 1024 * 1024)):
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(obj, dict) or not isinstance(obj.get("message"), dict):
            continue
        if obj.get("type") not in ("assistant", "user") or obj.get("isMeta"):
            continue
        try:
            at = datetime.fromisoformat(obj["timestamp"]).timestamp()
        except (ValueError, KeyError, TypeError, OverflowError, OSError):
            continue
        blocks = obj.get("message", {}).get("content", [])
        if isinstance(blocks, str):
            blocks = [{"type": "text", "text": blocks}]
        for b in blocks or []:
            if not isinstance(b, dict):
                continue
            k = b.get("type")
            if k == "text":
                yield (
                    at,
                    "Task" if obj["type"] == "user" else "Reply",
                    brief(b["text"]),
                    "",
                    "",
                )
            elif k == "tool_result":
                results[b.get("tool_use_id")] = bool(b.get("is_error"))
            elif k == "tool_use":
                tool = b.get("name", "Tool")
                args = b.get("input") or {}
                failed = results.get(b.get("id"))
                path = path_for(a, args.get("file_path"))
                if path and tool in ("Edit", "Write", "MultiEdit"):
                    diff = []
                    for edit in args.get("edits") or [args]:
                        old = edit.get("old_string", "")[:32000]
                        new = edit.get("new_string", edit.get("content", ""))[:32000]
                        diff.extend(
                            difflib.unified_diff(
                                old.splitlines(), new.splitlines(), lineterm=""
                            )
                        )
                    desc = (
                        tool
                        + " "
                        + os.path.basename(path)
                        + (
                            " · failed"
                            if failed
                            else " · pending"
                            if failed is None
                            else " · completed"
                        )
                    )
                    yield (
                        at,
                        "Edit",
                        desc,
                        "" if failed else path,
                        "\n".join(diff)[:64000],
                    )
                else:
                    desc = (
                        command(args.get("command"))
                        if tool == "Bash"
                        else tool + " " + os.path.basename(path)
                    )
                    yield (at, "Failed" if failed else "Tool", desc, "", "")


def events(a):
    rows = []
    if records.session_id(a.get("sid")):
        try:
            for row in codex(a) if a["app"] == "CODEX" else claude(a):
                rows.append(row)
                if len(rows) >= 100:
                    break
        except (
            OSError,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
            IndexError,
            sqlite3.Error,
        ):
            pass
    if not rows:
        return a.get("actions", [])
    return rows


def overlaps(agents, at=None):
    at = time.time() if at is None else at
    paths = {}
    for a in agents:
        if a["depart"]:
            continue
        for path, stamp in a.get("writes", {}).items():
            if stamp > at - 120:
                paths.setdefault(path, {})[a["key"]] = a["name"]
    return {p: owners for p, owners in paths.items() if len(owners) > 1}


def recent_writes(a):
    if not records.session_id(a.get("sid")):
        return {}
    edits = {}
    try:
        if a["app"] == "CODEX":
            with closing(
                sources.database(sources.CODEX / "thread_history_1.sqlite")
            ) as db:
                rows = db.execute(
                    """SELECT ts, json_extract(ch.value,'$.path') FROM
                   (SELECT item_type,item_json,coalesce(completed_at_ms,started_at_ms,created_at_ms)/1000. ts
                    FROM thread_items WHERE thread_id=? ORDER BY rollout_ordinal DESC LIMIT 60) AS q,
                   json_each(CASE WHEN item_type='fileChange' THEN json_extract(item_json,'$.changes') ELSE '[]' END) AS ch
                   WHERE ts>? AND json_extract(item_json,'$.status')!='failed'""",
                    (a["sid"], time.time() - 120),
                )
                for stamp, name in rows:
                    path = path_for(a, name)
                    if path:
                        edits[path] = max(stamp, edits.get(path, 0))
        else:
            for stamp, _, _, path, _ in claude(a):
                if stamp < time.time() - 120:
                    break
                if path:
                    edits.setdefault(path, stamp)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        pass
    return edits
