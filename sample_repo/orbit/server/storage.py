"""JSON-file persistence for Orbit.

One JsonStore instance owns one data file. Writes are atomic (temp file +
os.replace) so a crash mid-save can never corrupt the board. This is the
single point where tasks touch the disk — both the HTTP server and the CLI
go through this class, which is what keeps them consistent with each other.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path

from .models import Project, Task


class StorageError(RuntimeError):
    """Raised when the data file exists but cannot be read or parsed."""


class JsonStore:
    """Loads the whole board into memory; saves it back atomically."""

    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._tasks: dict[str, Task] = {}
        self._projects: dict[str, Project] = {}
        self._loaded = False

    # ------------------------------------------------------------ loading
    def load(self) -> None:
        """Read the data file (if any) into memory. Idempotent."""
        with self._lock:
            if self._loaded:
                return
            if self.path.exists():
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as e:
                    raise StorageError(f"cannot read {self.path}: {e}") from e
                self._tasks = {t["id"]: Task.from_dict(t)
                               for t in raw.get("tasks", [])}
                self._projects = {p["id"]: Project.from_dict(p)
                                  for p in raw.get("projects", [])}
            self._loaded = True

    def save(self) -> None:
        """Write the in-memory board to disk atomically."""
        with self._lock:
            payload = {
                "tasks": [t.to_dict() for t in self._tasks.values()],
                "projects": [p.to_dict() for p in self._projects.values()],
            }
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2)
                os.replace(tmp, self.path)   # atomic on POSIX & Windows
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)

    # ------------------------------------------------------------ tasks
    def list_tasks(self, status: str | None = None,
                   project_id: str | None = None) -> list[Task]:
        """Tasks sorted urgent-first, then newest-first."""
        self.load()
        out = list(self._tasks.values())
        if status:
            out = [t for t in out if t.status == status]
        if project_id:
            out = [t for t in out if t.project_id == project_id]
        rank = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
        out.sort(key=lambda t: (rank.get(t.priority, 9), -t.created_at))
        return out

    def get_task(self, task_id: str) -> Task | None:
        self.load()
        return self._tasks.get(task_id)

    def upsert_task(self, task: Task) -> Task:
        """Insert or replace a task, then persist immediately."""
        with self._lock:
            self.load()
            self._tasks[task.id] = task
            self.save()
        return task

    def delete_task(self, task_id: str) -> bool:
        """Remove a task; returns False if it never existed."""
        with self._lock:
            self.load()
            existed = self._tasks.pop(task_id, None) is not None
            if existed:
                self.save()
        return existed

    # ------------------------------------------------------------ projects
    def list_projects(self) -> list[Project]:
        self.load()
        return sorted(self._projects.values(), key=lambda p: p.name.lower())

    def upsert_project(self, project: Project) -> Project:
        with self._lock:
            self.load()
            self._projects[project.id] = project
            self.save()
        return project

    # ------------------------------------------------------------ stats
    def stats(self) -> dict:
        """Board-level counts used by the web dashboard header."""
        self.load()
        by_status = {s: 0 for s in ("todo", "doing", "done", "archived")}
        for t in self._tasks.values():
            by_status[t.status] = by_status.get(t.status, 0) + 1
        return {"total": len(self._tasks), "by_status": by_status,
                "projects": len(self._projects)}
