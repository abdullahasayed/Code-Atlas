"""SQLite-backed index store. One database per indexed repo under data/index/.

Chosen over JSON blobs deliberately: a 300k-line repo yields ~10⁵ units, and
SQLite gives lazy queries, incremental batch commits during indexing, and no
extra dependencies (stdlib).
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Iterable, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS units (
    id TEXT PRIMARY KEY,
    level INTEGER NOT NULL,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    qname TEXT NOT NULL,
    path TEXT NOT NULL,
    lang TEXT,
    start_line INTEGER,
    end_line INTEGER,
    parent_id TEXT,
    hash TEXT,
    meta TEXT
);
CREATE INDEX IF NOT EXISTS idx_units_parent ON units(parent_id);
CREATE INDEX IF NOT EXISTS idx_units_qname ON units(qname);
CREATE INDEX IF NOT EXISTS idx_units_name ON units(name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_units_kind ON units(kind);
CREATE TABLE IF NOT EXISTS edges (
    src TEXT NOT NULL,
    dst TEXT NOT NULL,
    kind TEXT NOT NULL,
    count INTEGER DEFAULT 1,
    PRIMARY KEY (src, dst, kind)
);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON edges(dst);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""

UNIT_COLS = ("id", "level", "kind", "name", "qname", "path", "lang",
             "start_line", "end_line", "parent_id", "hash", "meta")


def row_to_unit(row) -> dict:
    d = dict(zip(UNIT_COLS, row))
    d["meta"] = json.loads(d["meta"]) if d["meta"] else {}
    return d


class Store:
    """Thread-safe-enough wrapper: one connection per thread.

    Journal-mode pragmas take write locks, so they run only on the writer
    path (`init_schema`, i.e. the indexer). Reader connections just set a
    busy timeout — this keeps many concurrent API threads from ever
    contending over pragmas ("database is locked").
    """

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._local = threading.local()

    @property
    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.db_path, timeout=30)
            c.execute("PRAGMA busy_timeout=15000")
            self._local.conn = c
        return c

    def init_schema(self):
        """Writer-side setup: pick the fastest journal mode the filesystem
        actually supports (WAL fails on some network/virtual mounts — the
        failure can be delayed, hence the probe write)."""
        c = self.conn
        try:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("CREATE TABLE IF NOT EXISTS _probe(x)")
            c.execute("INSERT INTO _probe VALUES (1)")
            c.execute("DELETE FROM _probe")
            c.commit()
        except sqlite3.OperationalError:
            try:
                c.rollback()
            except sqlite3.Error:
                pass
            c.execute("PRAGMA journal_mode=DELETE")
        c.execute("PRAGMA synchronous=NORMAL")
        c.executescript(SCHEMA)
        c.commit()

    # ------------------------------------------------------------ writes
    def insert_units(self, rows: Iterable[tuple]):
        self.conn.executemany(
            f"INSERT OR REPLACE INTO units ({','.join(UNIT_COLS)}) "
            f"VALUES ({','.join('?' * len(UNIT_COLS))})", rows)

    def update_unit_fields(self, uid: str, **fields):
        sets = ", ".join(f"{k}=?" for k in fields)
        self.conn.execute(f"UPDATE units SET {sets} WHERE id=?",
                          (*fields.values(), uid))

    def add_edges(self, triples: Iterable[tuple[str, str, str]]):
        agg: dict[tuple, int] = {}
        for t in triples:
            agg[t] = agg.get(t, 0) + 1
        self.conn.executemany(
            "INSERT INTO edges (src, dst, kind, count) VALUES (?,?,?,?) "
            "ON CONFLICT(src,dst,kind) DO UPDATE SET count = count + excluded.count",
            [(s, d, k, n) for (s, d, k), n in agg.items()])

    def set_meta(self, key: str, value):
        self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?,?)",
                          (key, json.dumps(value)))
        self.conn.commit()

    def commit(self):
        self.conn.commit()

    # ------------------------------------------------------------ reads
    def get_meta(self, key: str, default=None):
        r = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else default

    def get_unit(self, uid: str) -> Optional[dict]:
        r = self.conn.execute(
            f"SELECT {','.join(UNIT_COLS)} FROM units WHERE id=?", (uid,)).fetchone()
        return row_to_unit(r) if r else None

    def get_by_qname(self, qname: str) -> Optional[dict]:
        r = self.conn.execute(
            f"SELECT {','.join(UNIT_COLS)} FROM units WHERE qname=?", (qname,)).fetchone()
        return row_to_unit(r) if r else None

    def children(self, uid: str, min_level: int = 0) -> list[dict]:
        rs = self.conn.execute(
            f"SELECT {','.join(UNIT_COLS)} FROM units "
            "WHERE parent_id=? AND level>=? ORDER BY start_line, name",
            (uid, min_level)).fetchall()
        return [row_to_unit(r) for r in rs]

    def child_counts(self, uids: list[str]) -> dict[str, int]:
        if not uids:
            return {}
        q = ",".join("?" * len(uids))
        rs = self.conn.execute(
            f"SELECT parent_id, COUNT(*) FROM units WHERE parent_id IN ({q}) "
            "GROUP BY parent_id", uids).fetchall()
        return {r[0]: r[1] for r in rs}

    def units_by_kind(self, kinds: tuple[str, ...]) -> list[dict]:
        q = ",".join("?" * len(kinds))
        rs = self.conn.execute(
            f"SELECT {','.join(UNIT_COLS)} FROM units WHERE kind IN ({q})", kinds).fetchall()
        return [row_to_unit(r) for r in rs]

    def parent_map(self) -> dict[str, Optional[str]]:
        rs = self.conn.execute("SELECT id, parent_id FROM units").fetchall()
        return {r[0]: r[1] for r in rs}

    def all_edges(self) -> list[tuple[str, str, str, int]]:
        return self.conn.execute("SELECT src, dst, kind, count FROM edges").fetchall()

    def edges_touching(self, uid: str) -> dict[str, list[tuple[str, str, int]]]:
        """{'out': [(dst, kind, count)], 'in': [(src, kind, count)]}"""
        out = self.conn.execute(
            "SELECT dst, kind, count FROM edges WHERE src=?", (uid,)).fetchall()
        inc = self.conn.execute(
            "SELECT src, kind, count FROM edges WHERE dst=?", (uid,)).fetchall()
        return {"out": out, "in": inc}

    def search(self, q: str, limit: int = 50) -> list[dict]:
        like = f"%{q}%"
        rs = self.conn.execute(
            f"""SELECT {','.join(UNIT_COLS)},
                CASE WHEN name = ? COLLATE NOCASE THEN 0
                     WHEN name LIKE ? COLLATE NOCASE THEN 1
                     WHEN name LIKE ? COLLATE NOCASE THEN 2
                     ELSE 3 END AS rank
                FROM units
                WHERE level >= 1 AND kind != 'external'
                  AND (name LIKE ? COLLATE NOCASE OR qname LIKE ? COLLATE NOCASE)
                ORDER BY rank, level DESC, length(name), name LIMIT ?""",
            (q, f"{q}%", like, like, like, limit)).fetchall()
        return [row_to_unit(r[:len(UNIT_COLS)]) for r in rs]

    def counts(self) -> dict:
        rs = self.conn.execute(
            "SELECT kind, COUNT(*) FROM units GROUP BY kind").fetchall()
        by_kind = {r[0]: r[1] for r in rs}
        loc = self.conn.execute(
            "SELECT COALESCE(SUM(json_extract(meta,'$.loc')),0) FROM units WHERE kind='file'"
        ).fetchone()[0]
        return {"by_kind": by_kind, "files": by_kind.get("file", 0),
                "units": sum(by_kind.values()), "loc": int(loc or 0)}

    def all_files(self) -> list[dict]:
        rs = self.conn.execute(
            f"SELECT {','.join(UNIT_COLS)} FROM units WHERE kind='file' ORDER BY path").fetchall()
        return [row_to_unit(r) for r in rs]
