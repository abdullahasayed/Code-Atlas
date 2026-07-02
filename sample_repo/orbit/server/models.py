"""Domain models for Orbit: tasks, projects, and the rules that govern them.

This module owns *what a task is allowed to do*; persistence lives in
storage.py and transport in app.py, so the state machine here can be tested
without a server or a disk.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field, asdict

STATUSES = ("todo", "doing", "done", "archived")

# Legal state machine: a task may only move along these arrows.
ALLOWED_TRANSITIONS = {
    "todo": {"doing", "done", "archived"},
    "doing": {"todo", "done"},
    "done": {"archived", "todo"},
    "archived": set(),
}

PRIORITIES = ("low", "normal", "high", "urgent")


class ValidationError(ValueError):
    """Raised when user input violates a model invariant."""


class InvalidTransition(ValidationError):
    """Raised when a task is asked to move to a state it cannot reach."""


def new_id() -> str:
    """Random 12-char hex id — short enough for CLI use, unique enough here."""
    return uuid.uuid4().hex[:12]


def validate_title(title: str) -> str:
    """Normalize and validate a task title; returns the cleaned value."""
    cleaned = " ".join(title.split())
    if not cleaned:
        raise ValidationError("title must not be empty")
    if len(cleaned) > 200:
        raise ValidationError("title must be 200 characters or fewer")
    return cleaned


@dataclass
class Task:
    """A single unit of work moving through the Orbit board."""

    title: str
    id: str = field(default_factory=new_id)
    status: str = "todo"
    priority: str = "normal"
    project_id: str | None = None
    tags: list[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def __post_init__(self):
        self.title = validate_title(self.title)
        if self.status not in STATUSES:
            raise ValidationError(f"unknown status {self.status!r}")
        if self.priority not in PRIORITIES:
            raise ValidationError(f"unknown priority {self.priority!r}")

    def transition(self, new_status: str) -> "Task":
        """Move the task through the state machine, enforcing legal arrows."""
        if new_status not in STATUSES:
            raise ValidationError(f"unknown status {new_status!r}")
        allowed = ALLOWED_TRANSITIONS[self.status]
        if new_status not in allowed:
            raise InvalidTransition(
                f"cannot move {self.status!r} → {new_status!r}; "
                f"allowed: {sorted(allowed) or 'none (terminal state)'}")
        self.status = new_status
        self.touch()
        return self

    def touch(self) -> None:
        """Bump the modification timestamp (called by every mutation)."""
        self.updated_at = time.time()

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Task":
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)


@dataclass
class Project:
    """A named bucket that tasks can belong to."""

    name: str
    id: str = field(default_factory=new_id)
    color: str = "#7c6ff0"

    def __post_init__(self):
        self.name = " ".join(self.name.split())
        if not self.name:
            raise ValidationError("project name must not be empty")
        if not self.color.startswith("#") or len(self.color) not in (4, 7):
            raise ValidationError(f"bad color {self.color!r}; expected #rgb or #rrggbb")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Project":
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)
