"""Ingestion: resolve a source (git URL or local path) to a directory, then
walk it yielding source files worth indexing — with guards so huge repos,
vendored trees, binaries and generated files never freeze the pipeline.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

from . import config
from .languages import CODE_LANGS, detect_language

GIT_URL_RE = re.compile(r"^(https?://|git@|ssh://|git://)")


class IngestError(Exception):
    pass


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9._-]+", "-", text).strip("-").lower()
    return s or "repo"


def resolve_source(source: str, progress=None) -> tuple[Path, str]:
    """Return (root_path, display_name). Clones git URLs (depth 1)."""
    source = source.strip()
    if GIT_URL_RE.match(source):
        name = slugify(source.rstrip("/").split("/")[-1].removesuffix(".git"))
        dest = config.CLONE_DIR / name
        if dest.exists() and (dest / ".git").exists():
            return dest, name  # already cloned; reuse
        if progress:
            progress("cloning", 0, 0, f"Cloning {source} (shallow)…")
        try:
            subprocess.run(
                ["git", "clone", "--depth", "1", "--single-branch", source, str(dest)],
                check=True, capture_output=True, text=True, timeout=600,
            )
        except FileNotFoundError:
            raise IngestError("git is not installed or not on PATH")
        except subprocess.TimeoutExpired:
            raise IngestError("git clone timed out after 10 minutes")
        except subprocess.CalledProcessError as e:
            raise IngestError(f"git clone failed: {e.stderr.strip()[:400]}")
        return dest, name
    p = Path(source).expanduser().resolve()
    if not p.exists():
        raise IngestError(f"Path does not exist: {p}")
    if not p.is_dir():
        raise IngestError(f"Not a directory: {p}")
    return p, p.name


@dataclass
class SourceFile:
    path: Path            # absolute
    rel: str              # repo-relative, posix separators
    lang: str
    size: int
    text: str
    loc: int              # non-blank lines


def _looks_binary(head: bytes) -> bool:
    return b"\x00" in head


def _looks_generated(text: str, rel: str) -> bool:
    if rel.endswith(config.SKIP_FILE_SUFFIXES):
        return True
    lines = text.splitlines()
    if not lines:
        return False
    sample = lines[: min(len(lines), 50)]
    avg = sum(len(l) for l in sample) / len(sample)
    return avg > config.MAX_MINIFIED_AVG_LINE


def walk_repo(root: Path, progress=None, skip_extra: Optional[set[str]] = None
              ) -> Iterator[SourceFile]:
    """Yield indexable source files under `root`, depth-first, sorted."""
    count = 0
    skip_dirs = config.SKIP_DIRS | (skip_extra or set())
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            entries = sorted(d.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
        except (PermissionError, OSError):
            continue
        for p in entries:
            name = p.name
            if p.is_dir():
                if name in skip_dirs or name.startswith(".") and name not in {".github"}:
                    continue
                if p.is_symlink():
                    continue
                stack.append(p)
                continue
            if not p.is_file() or p.is_symlink():
                continue
            if name in config.SKIP_FILE_NAMES:
                continue
            lang = detect_language(name)
            if lang is None:
                continue
            try:
                size = p.stat().st_size
            except OSError:
                continue
            if size == 0 or size > config.MAX_FILE_BYTES:
                continue
            try:
                with open(p, "rb") as f:
                    raw = f.read()
            except OSError:
                continue
            if _looks_binary(raw[:8192]):
                continue
            rel = p.relative_to(root).as_posix()
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                try:
                    text = raw.decode("latin-1")
                except Exception:
                    continue
            if lang in CODE_LANGS and _looks_generated(text, rel):
                continue
            loc = sum(1 for l in text.splitlines() if l.strip())
            yield SourceFile(path=p, rel=rel, lang=lang, size=size, text=text, loc=loc)
            count += 1
            if count >= config.MAX_FILES:
                if progress:
                    progress("walking", count, count,
                             f"Stopping at {config.MAX_FILES} files (guard rail)")
                return
