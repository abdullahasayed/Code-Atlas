"""Orbit command-line client.

Talks directly to the JsonStore (same file the server uses) — no HTTP —
so it works offline and demonstrates a second consumer of the storage layer.

    python -m cli.orbit_cli add "Ship the release" --priority high
    python -m cli.orbit_cli list --status todo
    python -m cli.orbit_cli done 4f3a9c
"""
from __future__ import annotations

import argparse
import sys
import time

from server.models import Task, ValidationError
from server.storage import JsonStore
from shared.config import load_config


def format_age(created_at: float) -> str:
    """Compact human age: 42s, 7m, 3h, 5d."""
    delta = max(0, time.time() - created_at)
    for limit, suffix in ((60, "s"), (3600, "m"), (86400, "h")):
        if delta < limit:
            return f"{int(delta / (limit / 60)) if suffix != 's' else int(delta)}{suffix}"
    return f"{int(delta / 86400)}d"


def format_table(rows: list[list[str]], headers: list[str]) -> str:
    """Minimal fixed-width table renderer (no external deps)."""
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    def line(cells):
        return "  ".join(c.ljust(w) for c, w in zip(cells, widths))
    out = [line(headers), line(["-" * w for w in widths])]
    out.extend(line(r) for r in rows)
    return "\n".join(out)


def cmd_add(store: JsonStore, args) -> int:
    try:
        task = Task(title=args.title, priority=args.priority)
    except ValidationError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    store.upsert_task(task)
    print(f"added {task.id}  {task.title}")
    return 0


def cmd_list(store: JsonStore, args) -> int:
    tasks = store.list_tasks(status=args.status)
    if not tasks:
        print("no tasks" + (f" with status {args.status}" if args.status else ""))
        return 0
    rows = [[t.id, t.status, t.priority, format_age(t.created_at), t.title]
            for t in tasks]
    print(format_table(rows, ["id", "status", "prio", "age", "title"]))
    return 0


def cmd_done(store: JsonStore, args) -> int:
    task = store.get_task(args.id)
    if task is None:
        # allow unique prefixes: `orbit done 4f3` matches 4f3a9c…
        matches = [t for t in store.list_tasks() if t.id.startswith(args.id)]
        if len(matches) != 1:
            print(f"error: no unique task matching {args.id!r}", file=sys.stderr)
            return 1
        task = matches[0]
    try:
        task.transition("done")
    except ValidationError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    store.upsert_task(task)
    print(f"done {task.id}  {task.title}")
    return 0


def cmd_rm(store: JsonStore, args) -> int:
    if store.delete_task(args.id):
        print(f"removed {args.id}")
        return 0
    print(f"error: no task {args.id!r}", file=sys.stderr)
    return 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="orbit", description="Orbit task tracker CLI")
    sub = p.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="create a task")
    add.add_argument("title")
    add.add_argument("--priority", choices=("low", "normal", "high", "urgent"),
                     default="normal")
    add.set_defaults(fn=cmd_add)

    ls = sub.add_parser("list", help="list tasks")
    ls.add_argument("--status", choices=("todo", "doing", "done", "archived"))
    ls.set_defaults(fn=cmd_list)

    done = sub.add_parser("done", help="mark a task done (id or unique prefix)")
    done.add_argument("id")
    done.set_defaults(fn=cmd_done)

    rm = sub.add_parser("rm", help="delete a task")
    rm.add_argument("id")
    rm.set_defaults(fn=cmd_rm)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = load_config()
    store = JsonStore(cfg.data_file)
    return args.fn(store, args)


if __name__ == "__main__":
    raise SystemExit(main())
