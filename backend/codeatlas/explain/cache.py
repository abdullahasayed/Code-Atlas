"""Disk cache for explanations: data/cache/<k[:2]>/<key>.json.

The exact same read path serves (a) explanations hand-written during the
build for the sample repo, (b) structural fallback output, and (c) live LLM
output — so configuring a real backend later changes nothing else.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .base import Explanation


class DiskCache:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, key: str) -> Optional[Explanation]:
        p = self._path(key)
        if not p.exists():
            return None
        try:
            return Explanation.from_dict(json.loads(p.read_text()))
        except Exception:
            return None

    def put(self, key: str, exp: Explanation):
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(exp.to_dict(), ensure_ascii=False, indent=0))
        tmp.replace(p)

    def stats(self) -> dict:
        n = sum(1 for _ in self.root.glob("*/*.json"))
        return {"entries": n, "root": str(self.root)}
