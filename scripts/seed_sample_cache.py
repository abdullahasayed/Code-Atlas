#!/usr/bin/env python3
"""Seed the explanation disk cache with the curated write-ups for the bundled
Orbit sample repo.

The curated texts (scripts/orbit_explanations/) use [[q:<qname>|label]] links;
this script resolves them to unit ids from the index, computes the standard
cache key sha256(prompt_version | level | code-hash), and writes entries with
generated_by='curated' — through the same DiskCache the live backends use.

Cache keys depend only on code content, so the shipped cache is portable to
any machine that indexes the identical sample source.

Usage: python scripts/seed_sample_cache.py [--check]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
sys.path.insert(0, str(HERE))

from codeatlas import config                                    # noqa: E402
from codeatlas.explain.base import Explanation, cache_key       # noqa: E402
from codeatlas.explain.cache import DiskCache                   # noqa: E402
from codeatlas.indexer import index_repo                        # noqa: E402
from codeatlas.store import Store                               # noqa: E402
from orbit_explanations import EXPLANATIONS                     # noqa: E402

QLINK = re.compile(r"\[\[q:([^\]|]+)\|([^\]|]+)\]\]")


def main() -> int:
    check_only = "--check" in sys.argv
    db = config.INDEX_DIR / "orbit-sample.db"
    if not db.exists():
        print("indexing sample repo first…")
        index_repo(str(config.SAMPLE_REPO), repo_id="orbit-sample",
                   display_name="Orbit (sample)")
    store = Store(db)
    cache = DiskCache(config.CACHE_DIR)

    qname_to_unit = {}
    for row in store.conn.execute(
            "SELECT qname, id, hash, level, kind FROM units").fetchall():
        qname_to_unit[row[0]] = {"id": row[1], "hash": row[2], "level": row[3],
                                 "kind": row[4]}

    dangling: list[tuple[str, str]] = []
    missing_units: list[str] = []
    written = 0

    for qname, text in EXPLANATIONS.items():
        unit = qname_to_unit.get(qname)
        if unit is None:
            missing_units.append(qname)
            continue

        def sub(m, _src=qname):
            target = qname_to_unit.get(m.group(1))
            if target is None:
                dangling.append((_src, m.group(1)))
                return m.group(2)
            return f"[[{target['id']}|{m.group(2)}]]"

        markdown = QLINK.sub(sub, text.strip())
        if not check_only:
            key = cache_key(unit["hash"], unit["level"])
            cache.put(key, Explanation(
                markdown=markdown, generated_by="curated",
                model="claude-fable-5", level=unit["level"], unit_qname=qname))
        written += 1

    # coverage: which units have no curated entry?
    uncovered = [q for q, u in qname_to_unit.items()
                 if q not in EXPLANATIONS and u["kind"] != "external"]

    print(f"curated entries written: {written}")
    if missing_units:
        print(f"⚠ {len(missing_units)} explanations reference units NOT in the "
              f"index (stale qnames):")
        for q in missing_units[:20]:
            print("   -", q)
    if dangling:
        print(f"⚠ {len(dangling)} dangling links (rendered as plain text):")
        for src, tgt in dangling[:20]:
            print(f"   - in {src}: {tgt}")
    if uncovered:
        print(f"note: {len(uncovered)} units have no curated entry "
              f"(structural fallback covers them):")
        for q in uncovered[:15]:
            print("   -", q)
    return 1 if (missing_units or dangling) else 0


if __name__ == "__main__":
    raise SystemExit(main())
