"""Explainer interface + disk cache key.

One interface, four backends (anthropic / openai-compatible / ollama /
structural). Every explanation is cached on disk keyed by
sha256(prompt_version | level | code-hash) — unchanged code is never
re-explained, which is what makes large repos affordable.
"""
from __future__ import annotations

import hashlib
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from typing import Optional

PROMPT_VERSION = "1"

LEVEL_NAMES = {0: "code block", 1: "function", 2: "file / class",
               3: "module", 4: "system"}


@dataclass
class Explanation:
    markdown: str
    generated_by: str            # 'structural' | 'anthropic' | 'openai' | 'ollama' | 'curated'
    model: Optional[str] = None
    level: int = 1
    unit_qname: str = ""
    prompt_version: str = PROMPT_VERSION
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Explanation":
        known = {k: d[k] for k in
                 ("markdown", "generated_by", "model", "level", "unit_qname",
                  "prompt_version", "created_at") if k in d}
        return Explanation(**known)


def cache_key(unit_hash: str, level: int,
              prompt_version: str = PROMPT_VERSION) -> str:
    """sha256 over (prompt version, level, code content hash)."""
    return hashlib.sha256(
        f"{prompt_version}|{level}|{unit_hash}".encode()).hexdigest()


class ExplainerError(Exception):
    pass


class Explainer(ABC):
    """explain(unit, context, level) -> Explanation"""

    name = "base"
    is_llm = False

    @abstractmethod
    def explain(self, unit: dict, context: dict, level: int) -> Explanation:
        ...
