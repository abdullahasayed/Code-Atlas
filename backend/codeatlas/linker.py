"""Cross-file resolution: turns raw import strings and call names into edges.

Heuristic by design (no type checker), tuned for precision over recall:
 - imports: language-aware path resolution within the repo; otherwise external
 - calls:   same-class → same-file → imported-files → unique-global
 - inherits: class bases resolved with the same ladder
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Optional


class LinkContext:
    """Lightweight in-RAM view of the repo needed for resolution."""

    def __init__(self):
        self.file_ids: dict[str, str] = {}            # rel path -> file unit id
        self.pathmap: dict[str, str] = {}             # normalized module path -> rel path
        self.basename: dict[str, list[str]] = defaultdict(list)  # "app" -> [rels]
        self.suffix_files: list[str] = []             # all rels (for suffix matching)
        # symbols: name -> [(unit_id, file_rel, class_id_or_None, kind)]
        self.symbols: dict[str, list[tuple]] = defaultdict(list)
        self.class_members: dict[str, dict[str, str]] = defaultdict(dict)  # class_id -> {name: fn_id}
        self.file_symbols: dict[str, dict[str, str]] = defaultdict(dict)   # rel -> {name: unit_id}
        self.imports_raw: dict[str, list[dict]] = defaultdict(list)        # rel -> [{raw,line}]
        self.file_lang: dict[str, str] = {}
        # populated during resolution:
        self.file_imports: dict[str, set[str]] = defaultdict(set)          # rel -> {rel}
        self.file_externals: dict[str, set[str]] = defaultdict(set)        # rel -> {pkg}

    def register_file(self, rel: str, file_id: str, lang: str):
        self.file_ids[rel] = file_id
        self.file_lang[rel] = lang
        self.suffix_files.append(rel)
        noext = rel.rsplit(".", 1)[0]
        self.pathmap[noext] = rel
        if noext.endswith("/__init__"):
            self.pathmap[noext[: -len("/__init__")]] = rel
        if noext.endswith("/mod"):          # rust mod.rs
            self.pathmap.setdefault(noext[:-4], rel)
        if noext.endswith("/index"):        # js index files
            self.pathmap.setdefault(noext[:-6], rel)
        base = noext.rsplit("/", 1)[-1]
        self.basename[base].append(rel)

    def register_symbol(self, name: str, unit_id: str, rel: str,
                        class_id: Optional[str], kind: str):
        self.symbols[name].append((unit_id, rel, class_id, kind))
        self.file_symbols[rel].setdefault(name, unit_id)
        if class_id:
            self.class_members[class_id].setdefault(name, unit_id)


# ------------------------------------------------------------------ imports

_STR_RE = re.compile(r"""['"]([^'"]+)['"]""")
_PY_IMPORT = re.compile(r"^\s*import\s+(.+)$")
_PY_FROM = re.compile(r"^\s*from\s+(\.*)([\w.]*)\s+import\s+(.+)$")
_JAVA_IMPORT = re.compile(r"import\s+(?:static\s+)?([\w.]+(?:\.\*)?)\s*;")
_RUST_USE = re.compile(r"use\s+([\w:]+)")


def _try_paths(ctx: LinkContext, candidates: list[str]) -> Optional[str]:
    for c in candidates:
        c = re.sub(r"/+", "/", c).strip("/")
        if c in ctx.pathmap:
            return ctx.pathmap[c]
        if c in ctx.file_ids:
            return c
    return None


def _norm_rel(base_dir: str, target: str) -> str:
    parts = (base_dir + "/" + target).split("/") if not target.startswith("/") else target.split("/")
    out: list[str] = []
    for p in parts:
        if p in ("", "."):
            continue
        if p == "..":
            if out:
                out.pop()
        else:
            out.append(p)
    return "/".join(out)


def _suffix_match(ctx: LinkContext, path_like: str) -> Optional[str]:
    """Unique repo file whose path ends with `path_like`."""
    hits = [r for r in ctx.suffix_files if r.endswith(path_like)]
    return hits[0] if len(hits) == 1 else None


def resolve_import(ctx: LinkContext, rel: str, raw: str) -> tuple[Optional[str], Optional[str]]:
    """-> (resolved_rel_path, external_pkg). Exactly one side is non-None (or both None)."""
    lang = ctx.file_lang.get(rel, "")
    d = rel.rsplit("/", 1)[0] if "/" in rel else ""

    if lang == "python":
        m = _PY_FROM.match(raw)
        if m:
            dots, mod, names = m.group(1), m.group(2), m.group(3)
            if dots:  # relative import
                up = d
                for _ in range(len(dots) - 1):
                    up = up.rsplit("/", 1)[0] if "/" in up else ""
                base = (up + "/" + mod.replace(".", "/")).strip("/") if mod else up
                first = names.split(",")[0].strip().split(" ")[0]
                hit = _try_paths(ctx, [base + "/" + first, base])
                return (hit, None) if hit else (None, None)
            base = mod.replace(".", "/")
            first = names.split(",")[0].strip().split(" ")[0]
            hit = _try_paths(ctx, [base + "/" + first, base, d + "/" + base])
            return (hit, None) if hit else (None, mod.split(".")[0] or None)
        m = _PY_IMPORT.match(raw)
        if m:
            for part in m.group(1).split(","):
                mod = part.strip().split(" ")[0]
                base = mod.replace(".", "/")
                hit = _try_paths(ctx, [base, d + "/" + base])
                if hit:
                    return hit, None
                return None, mod.split(".")[0]
        return None, None

    if lang in ("javascript", "typescript", "tsx"):
        m = _STR_RE.search(raw)
        if not m:
            return None, None
        spec = m.group(1)
        if spec.startswith("."):
            base = _norm_rel(d, spec)
            hit = _try_paths(ctx, [base])
            if hit:
                return hit, None
            for ext in (".ts", ".tsx", ".js", ".jsx", ".mjs", "/index.ts", "/index.js"):
                hit = _try_paths(ctx, [base + ext])
                if hit:
                    return hit, None
            return None, None
        return None, spec.split("/")[0] if not spec.startswith("@") else "/".join(spec.split("/")[:2])

    if lang in ("c", "cpp"):
        m = re.search(r'"([^"]+)"', raw)
        if m:
            inc = m.group(1)
            hit = _try_paths(ctx, [_norm_rel(d, inc), inc]) or _suffix_match(ctx, inc.split("/")[-1])
            return (hit, None) if hit else (None, None)
        m = re.search(r"<([^>]+)>", raw)
        return (None, m.group(1).split("/")[0].split(".")[0]) if m else (None, None)

    if lang == "java":
        m = _JAVA_IMPORT.search(raw)
        if m:
            fq = m.group(1).removesuffix(".*")
            hit = _suffix_match(ctx, fq.replace(".", "/") + ".java")
            if hit:
                return hit, None
            return None, ".".join(fq.split(".")[:2])
        return None, None

    if lang == "go":
        m = _STR_RE.search(raw)
        if not m:
            return None, None
        spec = m.group(1)
        parts = spec.split("/")
        for i in range(len(parts)):
            sub = "/".join(parts[i:])
            hits = sorted({r for r in ctx.suffix_files
                           if r.startswith(sub + "/") and r.endswith(".go") and "/" not in r[len(sub) + 1:]})
            if hits:
                return hits[0], None
        return None, parts[0]

    if lang == "rust":
        m = _RUST_USE.search(raw)
        if not m:
            return None, None
        segs = [s for s in m.group(1).split("::") if s]
        if not segs:
            return None, None
        head = segs[0]
        if head in ("crate", "self", "super"):
            if head == "crate":
                body = segs[1:]
                roots = ["src", ""]
            elif head == "self":
                body, roots = segs[1:], [d]
            else:  # super
                body, roots = segs[1:], [d.rsplit("/", 1)[0] if "/" in d else ""]
            for k in range(len(body), 0, -1):
                sub = "/".join(body[:k])
                for r in roots:
                    hit = _try_paths(ctx, [f"{r}/{sub}", f"{r}/{sub}/mod"])
                    if hit:
                        return hit, None
            return None, None
        return None, head

    # fallback languages: try any quoted path, else give up quietly
    m = _STR_RE.search(raw)
    if m and "/" in m.group(1):
        hit = _suffix_match(ctx, m.group(1).split("/")[-1])
        if hit:
            return hit, None
    return None, None


# ------------------------------------------------------------------ calls

_COMMON_NOISE = {
    # ultra-common stdlib/builtin names that create false global matches
    "print", "len", "str", "int", "float", "list", "dict", "set", "range", "open",
    "get", "post", "put", "delete", "run", "main", "init", "new", "add", "remove",
    "append", "push", "pop", "map", "filter", "join", "split", "format", "log",
    "error", "warn", "info", "debug", "write", "read", "close", "next", "keys",
    "values", "items", "type", "isinstance", "super", "require", "test", "assert",
}


def resolve_call(ctx: LinkContext, name: str, rel: str,
                 class_id: Optional[str]) -> Optional[str]:
    if class_id and name in ctx.class_members.get(class_id, {}):
        return ctx.class_members[class_id][name]
    if name in ctx.file_symbols.get(rel, {}):
        return ctx.file_symbols[rel][name]
    for imp_rel in ctx.file_imports.get(rel, ()):
        hit = ctx.file_symbols.get(imp_rel, {}).get(name)
        if hit:
            return hit
    if name in _COMMON_NOISE:
        return None
    cands = ctx.symbols.get(name, ())
    if len(cands) == 1:
        return cands[0][0]
    return None
