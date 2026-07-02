"""ExplainService: assembles bottom-up context for a unit, consults the disk
cache, invokes the active backend, and post-processes cross-links.

Precedence in the cache: curated/LLM entries are always served; structural
entries are transparently regenerated once a live backend is configured.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from ..store import Store
from .base import Explanation, ExplainerError, cache_key
from .cache import DiskCache
from .structural import StructuralExplainer

LINK_RE = re.compile(r"\[\[([0-9a-f]{8,40})\|([^\]|]+)\]\]")

_ENTRY_NAMES = {"main", "app", "index", "cli", "server", "__main__", "run", "start"}
_CALL_NOISE = {"if", "for", "while", "return", "switch", "def", "print", "len",
               "str", "int", "self", "this", "super", "new", "typeof", "await"}


def _brief(u: dict) -> dict:
    return {"id": u["id"], "name": u["name"], "kind": u["kind"],
            "qname": u.get("qname", ""), "loc": (u.get("meta") or {}).get("loc")
            or (u.get("end_line", 0) - u.get("start_line", 0) + 1)}


class ExplainService:
    def __init__(self, store: Store, repo_root: Path, cache: DiskCache,
                 backend_factory):
        self.store = store
        self.root = Path(repo_root)
        self.cache = cache
        self.backend_factory = backend_factory   # () -> Explainer
        self.structural = StructuralExplainer()
        self._src_cache: dict[str, list[str]] = {}

    # ------------------------------------------------------------ source
    def file_lines(self, rel: str) -> list[str]:
        if rel not in self._src_cache:
            try:
                text = (self.root / rel).read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            if len(self._src_cache) > 64:
                self._src_cache.clear()
            self._src_cache[rel] = text.splitlines()
        return self._src_cache[rel]

    def unit_code(self, unit: dict) -> str:
        if unit["kind"] in ("module", "system", "external"):
            return ""
        lines = self.file_lines(unit["path"])
        return "\n".join(lines[unit["start_line"] - 1: unit["end_line"]])

    # ------------------------------------------------------------ context
    def _neighbors(self, uid: str) -> dict:
        t = self.store.edges_touching(uid)
        out: dict[str, list[dict]] = {"callees": [], "imports": [], "inherits": [],
                                      "callers": [], "imported_by": [], "inherited_by": []}
        ext: list[str] = []
        for dst, kind, _n in t["out"]:
            u = self.store.get_unit(dst)
            if not u:
                continue
            if u["kind"] == "external":
                ext.append(u["name"])
            elif kind == "calls":
                out["callees"].append(_brief(u))
            elif kind == "imports":
                out["imports"].append(_brief(u))
            elif kind == "inherits":
                out["inherits"].append(_brief(u))
        for src, kind, _n in t["in"]:
            u = self.store.get_unit(src)
            if not u:
                continue
            if kind == "calls":
                out["callers"].append(_brief(u))
            elif kind == "imports":
                out["imported_by"].append(_brief(u))
            elif kind == "inherits":
                out["inherited_by"].append(_brief(u))
        out["externals"] = sorted(set(ext))
        return out

    def _child_summary_line(self, u: dict) -> str:
        """One-liner for bottom-up grounding: cached first sentence, else facts."""
        exp = self.cache.get(cache_key(u["hash"], u["level"]))
        if exp:
            text = LINK_RE.sub(lambda m: m.group(2), exp.markdown)
            text = re.sub(r"[#*`>]", "", text).strip()
            for line in text.splitlines():
                line = line.strip()
                if len(line) > 30:
                    return (line[:220] + "…") if len(line) > 220 else line
        m = u.get("meta") or {}
        if u["kind"] == "file":
            return f"{u.get('lang','?')} file, {m.get('loc', '?')} lines"
        if u["kind"] == "module":
            return f"module with {m.get('file_count','?')} files, {m.get('loc','?')} lines"
        if u["kind"] == "class":
            return m.get("docstring") or f"class, lines {u['start_line']}–{u['end_line']}"
        return m.get("docstring") or \
            f"{u['kind']}, lines {u['start_line']}–{u['end_line']}"

    def _hotspots(self, scope_prefix: Optional[str] = None, limit: int = 5) -> list[dict]:
        rows = self.store.conn.execute(
            """SELECT e.dst, SUM(e.count) AS n FROM edges e
               JOIN units u ON u.id = e.dst
               WHERE e.kind IN ('calls','imports') AND u.kind != 'external'
               GROUP BY e.dst ORDER BY n DESC LIMIT 60""").fetchall()
        out = []
        for dst, _n in rows:
            u = self.store.get_unit(dst)
            if not u:
                continue
            if scope_prefix is not None and not u["path"].startswith(scope_prefix):
                continue
            out.append(_brief(u))
            if len(out) >= limit:
                break
        return out

    def _entry_points(self, limit: int = 6) -> list[dict]:
        rows = self.store.conn.execute(
            """SELECT id FROM units WHERE kind IN ('file','function')
               AND lower(name) IN ({})""".format(
                ",".join(f"'{n}'" for n in _ENTRY_NAMES)) +
            " ORDER BY level DESC LIMIT 40").fetchall()
        seen, out = set(), []
        for (uid,) in rows:
            u = self.store.get_unit(uid)
            base = u["name"].lower()
            if base in seen:
                continue
            seen.add(base)
            out.append(_brief(u))
            if len(out) >= limit:
                break
        # files like main.py / index.ts count too
        if len(out) < limit:
            rows = self.store.conn.execute(
                "SELECT id, name FROM units WHERE kind='file'").fetchall()
            for uid, name in rows:
                stem = name.rsplit(".", 1)[0].lower()
                if stem in _ENTRY_NAMES and stem not in seen:
                    seen.add(stem)
                    u = self.store.get_unit(uid)
                    out.append(_brief(u))
                    if len(out) >= limit:
                        break
        return out

    def build_context(self, unit: dict) -> dict:
        level = unit["level"]
        ctx: dict = {}
        if unit.get("parent_id"):
            p = self.store.get_unit(unit["parent_id"])
            if p:
                ctx["parent"] = _brief(p)
        children = [c for c in self.store.children(unit["id"])
                    if c["kind"] != "block"]
        ctx["children"] = [_brief(c) for c in children]

        if level <= 2 and unit["kind"] != "module":
            ctx["code"] = self.unit_code(unit)

        if level in (1, 2):
            ctx.update(self._neighbors(unit["id"]))
            m = unit.get("meta") or {}
            raw_calls = m.get("calls") or []
            resolved = {c["name"].split(".")[-1] for c in ctx.get("callees", [])}
            ctx["unresolved_calls"] = sorted({c for c in raw_calls
                                              if c not in resolved
                                              and c not in _CALL_NOISE})[:8]
            if unit["kind"] == "file":
                ctx["externals"] = sorted({
                    e for e in ctx.get("externals", [])})
        if level == 0:
            code = self.unit_code(unit)
            names = re.findall(r"\b([A-Za-z_][A-Za-z0-9_]{2,})\s*\(", code)
            ctx["block_calls"] = [n for n in dict.fromkeys(names)
                                  if n not in _CALL_NOISE][:6]
            if unit.get("parent_id"):
                pass  # parent already set above
            ctx["code"] = code
        if level >= 2:
            ctx["child_summaries"] = [
                (c["id"], c["name"], self._child_summary_line(c))
                for c in children[:30]]
        if level == 3:
            ctx.update(self._module_deps(unit))
            ctx["hotspots"] = self._hotspots(scope_prefix=unit["qname"] + "/")
        if level == 4:
            ctx["hotspots"] = self._hotspots()
            ctx["entry_points"] = self._entry_points()
            ext_rows = self.store.conn.execute(
                """SELECT u.name, SUM(e.count) AS n FROM edges e
                   JOIN units u ON u.id = e.dst WHERE u.kind = 'external'
                   GROUP BY u.name ORDER BY n DESC LIMIT 12""").fetchall()
            ctx["externals"] = [r[0] for r in ext_rows]
        return ctx

    def _module_deps(self, unit: dict) -> dict:
        """Aggregate file-level import edges to sibling modules."""
        prefix = unit["qname"]
        rows = self.store.conn.execute(
            """SELECT uf.path, ut.path, ut.kind FROM edges e
               JOIN units uf ON uf.id = e.src JOIN units ut ON ut.id = e.dst
               WHERE e.kind = 'imports' AND uf.kind = 'file'""").fetchall()
        dep_mods, used_mods = set(), set()
        for src_path, dst_path, dst_kind in rows:
            if dst_kind == "external":
                continue
            src_in = src_path.startswith(prefix + "/") or src_path == prefix
            dst_in = dst_path.startswith(prefix + "/")
            if src_in and not dst_in:
                top = dst_path.split("/")[0]
                if top != prefix.split("/")[0]:
                    dep_mods.add(top)
            elif dst_in and not src_in:
                top = src_path.split("/")[0]
                if top != prefix.split("/")[0]:
                    used_mods.add(top)
        def mods(names):
            out = []
            for n in sorted(names):
                u = self.store.get_by_qname(n)
                if u and u["kind"] == "module":
                    out.append(_brief(u))
            return out
        return {"imports": mods(dep_mods), "imported_by": mods(used_mods)}

    # ------------------------------------------------------------ main entry
    def get_explanation(self, uid: str, force: bool = False) -> dict:
        unit = self.store.get_unit(uid)
        if unit is None:
            raise KeyError(uid)
        level = unit["level"]
        key = cache_key(unit["hash"], level)
        backend = self.backend_factory()
        cached = None if force else self.cache.get(key)
        warning = None
        if cached and (cached.generated_by != "structural" or not backend.is_llm):
            return self._respond(unit, cached, key, cached_hit=True)

        ctx = self.build_context(unit)
        try:
            exp = backend.explain(unit, ctx, level)
            if not exp.markdown.strip():
                raise ExplainerError(f"{backend.name}: empty response")
        except ExplainerError as e:
            if cached:
                return self._respond(unit, cached, key, cached_hit=True,
                                     warning=str(e))
            warning = str(e) if backend.is_llm else None
            exp = self.structural.explain(unit, ctx, level)
        self.cache.put(key, exp)
        return self._respond(unit, exp, key, cached_hit=False, warning=warning)

    def _respond(self, unit: dict, exp: Explanation, key: str,
                 cached_hit: bool, warning: Optional[str] = None) -> dict:
        links, seen = [], set()

        def sub(m):
            uid, label = m.group(1), m.group(2)
            u = self.store.get_unit(uid)
            if u is None:
                return label          # dangling link -> plain text
            if uid not in seen:
                seen.add(uid)
                links.append({"id": uid, "label": label, "kind": u["kind"],
                              "level": u["level"]})
            return m.group(0)

        markdown = LINK_RE.sub(sub, exp.markdown)
        return {"unit_id": unit["id"], "level": unit["level"],
                "markdown": markdown, "links": links,
                "generated_by": exp.generated_by, "model": exp.model,
                "cached": cached_hit, "cache_key": key, "warning": warning}
