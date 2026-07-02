"""Parse one source file into raw units (file → classes → functions → blocks)
plus raw import/call facts, using tree-sitter where a grammar is bundled and a
regex fallback otherwise. Pure & stateless: resolution happens in `graphbuild`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from . import config
from .ingest import SourceFile
from .languages import SPECS, TS_LANGS, get_parser


@dataclass
class RawUnit:
    kind: str                 # file | class | function | block
    name: str
    qname: str                # "rel/path.py::Class.method" (+ "#bN" for blocks)
    start_line: int           # 1-based inclusive
    end_line: int
    parent_qname: Optional[str]
    meta: dict = field(default_factory=dict)


@dataclass
class ParseResult:
    file: SourceFile
    units: list[RawUnit] = field(default_factory=list)      # file unit first
    imports: list[dict] = field(default_factory=list)       # {raw, line}
    parsed_with: str = "fallback"                            # tree-sitter | fallback | none


# =====================================================================
# tree-sitter path
# =====================================================================

def _node_text(node, limit: int = 200) -> str:
    t = node.text.decode("utf-8", errors="replace")
    return t if len(t) <= limit else t[:limit] + "…"


def _find_name(node, lang: str) -> Optional[str]:
    """Best-effort symbol name for a definition node."""
    n = node.child_by_field_name("name")
    if n is not None:
        return _node_text(n, 120)
    if lang in ("c", "cpp"):
        d = node.child_by_field_name("declarator")
        depth = 0
        while d is not None and depth < 8:
            if d.type in ("identifier", "field_identifier", "qualified_identifier",
                          "operator_name", "destructor_name"):
                return _node_text(d, 120)
            nxt = d.child_by_field_name("declarator")
            if nxt is None:
                for c in d.named_children:
                    if c.type in ("identifier", "field_identifier", "qualified_identifier"):
                        return _node_text(c, 120)
                break
            d = nxt
            depth += 1
    if lang == "rust" and node.type == "impl_item":
        t = node.child_by_field_name("type")
        tr = node.child_by_field_name("trait")
        if t is not None:
            base = _node_text(t, 60)
            return f"impl {_node_text(tr, 60)} for {base}" if tr is not None else f"impl {base}"
    for c in node.named_children:
        if c.type in ("identifier", "type_identifier", "field_identifier", "constant"):
            return _node_text(c, 120)
    return None


def _go_receiver(node) -> Optional[str]:
    recv = node.child_by_field_name("receiver")
    if recv is None:
        return None
    txt = _node_text(recv, 80)
    m = re.search(r"\*?\s*([A-Za-z_][A-Za-z0-9_]*)\s*[\)\]]?$", txt.strip("()"))
    return m.group(1) if m else None


def _call_name(node, lang: str) -> Optional[str]:
    """Rightmost identifier of a call target, e.g. `a.b.c(...)` -> `c`."""
    fn = node.child_by_field_name("function")
    if fn is None and node.type == "method_invocation":       # java
        fn = node.child_by_field_name("name")
    if fn is None and node.type == "object_creation_expression":  # java `new Foo()`
        fn = node.child_by_field_name("type")
    if fn is None and node.type == "macro_invocation":        # rust
        fn = node.child_by_field_name("macro")
    if fn is None:
        return None
    t = fn.type
    if t in ("identifier", "field_identifier", "property_identifier", "type_identifier"):
        return _node_text(fn, 80)
    for fld in ("property", "field", "name", "attribute"):
        sub = fn.child_by_field_name(fld)
        if sub is not None:
            return _node_text(sub, 80)
    if t in ("attribute", "member_expression", "selector_expression", "field_expression",
             "scoped_identifier", "qualified_identifier"):
        last = None
        for c in fn.named_children:
            if c.type in ("identifier", "field_identifier", "property_identifier"):
                last = c
        if last is not None:
            return _node_text(last, 80)
    if t == "identifier":
        return _node_text(fn, 80)
    return None


_PY_DOC_RE = re.compile(r'^[rbu]*["\']{1,3}')


def _py_docstring(body) -> Optional[str]:
    if body is None or body.named_child_count == 0:
        return None
    first = body.named_children[0]
    if first.type == "expression_statement" and first.named_child_count and \
            first.named_children[0].type == "string":
        raw = first.named_children[0].text.decode("utf-8", errors="replace")
        s = raw.strip().strip('"\'')
        s = re.sub(r"\s+", " ", s).strip()
        return s[:300] if s else None
    return None


def _make_blocks(fn_unit: RawUnit, body, spec, lines: list[str]) -> list[RawUnit]:
    """Split a function body into L0 statement-group blocks."""
    fn_len = fn_unit.end_line - fn_unit.start_line + 1
    if body is None or not (config.BLOCK_MIN_FN_LINES <= fn_len <= config.BLOCK_MAX_FN_LINES):
        return []
    stmts = [c for c in body.named_children if c.type != "comment"]
    if len(stmts) < 2:
        return []
    groups: list[tuple[int, int, str]] = []   # (start_line, end_line, label)
    cur: list = []

    def flush():
        if not cur:
            return
        s, e = cur[0].start_point[0] + 1, cur[-1].end_point[0] + 1
        first = lines[s - 1].strip() if s - 1 < len(lines) else ""
        groups.append((s, e, first[:70]))
        cur.clear()

    prev_end = None
    for st in stmts:
        s_line = st.start_point[0]
        if st.type in spec.compound:
            flush()
            s, e = st.start_point[0] + 1, st.end_point[0] + 1
            first = lines[s - 1].strip() if s - 1 < len(lines) else st.type
            groups.append((s, e, first[:70]))
            prev_end = st.end_point[0]
            continue
        if cur and prev_end is not None and s_line - prev_end > 1:
            flush()   # blank-line gap => new group
        cur.append(st)
        prev_end = st.end_point[0]
    flush()

    if len(groups) < 2:      # a single block adds nothing over the function itself
        return []
    while len(groups) > config.MAX_BLOCKS_PER_FN:   # merge smallest neighbors
        idx = min(range(len(groups) - 1),
                  key=lambda i: (groups[i][1] - groups[i][0]) + (groups[i + 1][1] - groups[i + 1][0]))
        a, b = groups[idx], groups[idx + 1]
        groups[idx: idx + 2] = [(a[0], b[1], a[2])]

    out = []
    for i, (s, e, label) in enumerate(groups, 1):
        out.append(RawUnit(
            kind="block", name=label or f"block {i}",
            qname=f"{fn_unit.qname}#b{i}",
            start_line=s, end_line=e, parent_qname=fn_unit.qname,
            meta={"index": i},
        ))
    return out


def _parse_treesitter(sf: SourceFile, parser) -> ParseResult:
    spec = SPECS[sf.lang]
    data = sf.text.encode("utf-8")
    tree = parser.parse(data)
    lines = sf.text.splitlines()
    res = ParseResult(file=sf, parsed_with="tree-sitter")

    file_unit = RawUnit(kind="file", name=sf.rel.rsplit("/", 1)[-1], qname=sf.rel,
                        start_line=1, end_line=max(1, len(lines)), parent_qname=None,
                        meta={"lang": sf.lang, "loc": sf.loc})
    res.units.append(file_unit)

    # Iterative walk. Stack entries: (node, parent_unit, class_prefix, enclosing_fn)
    stack = [(tree.root_node, file_unit, "", None)]
    seen_fn_names: dict[str, int] = {}

    while stack:
        node, parent_unit, prefix, enc_fn = stack.pop()
        t = node.type

        if t in spec.imports:
            res.imports.append({"raw": _node_text(node, 300),
                                "line": node.start_point[0] + 1})
            continue

        is_class = t in spec.classes
        is_fn = t in spec.functions
        # JS/TS: `const f = () => {}` and `const f = function () {}`
        if not is_fn and sf.lang in ("javascript", "typescript", "tsx") \
                and t == "variable_declarator":
            val = node.child_by_field_name("value")
            if val is not None and val.type in ("arrow_function", "function_expression",
                                                "function", "generator_function"):
                is_fn = True
        # Go: type_declaration wraps type_specs; structs/interfaces become classes
        if sf.lang == "go" and t == "type_declaration":
            for ts_node in node.named_children:
                if ts_node.type == "type_spec":
                    tname = ts_node.child_by_field_name("name")
                    ttype = ts_node.child_by_field_name("type")
                    if tname is not None and ttype is not None and \
                            ttype.type in ("struct_type", "interface_type"):
                        nm = _node_text(tname, 120)
                        qn = f"{sf.rel}::{prefix}{nm}" if prefix else f"{sf.rel}::{nm}"
                        res.units.append(RawUnit(
                            kind="class", name=nm, qname=qn,
                            start_line=node.start_point[0] + 1,
                            end_line=node.end_point[0] + 1,
                            parent_qname=parent_unit.qname,
                            meta={"kind_detail": ttype.type}))
            continue

        if is_class:
            nm = _find_name(node, sf.lang) or f"{t}@{node.start_point[0]+1}"
            qn = f"{sf.rel}::{prefix}{nm}"
            bases = []
            for fld in ("superclasses", "superclass", "interfaces", "heritage"):
                b = node.child_by_field_name(fld)
                if b is not None:
                    bases += re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", _node_text(b, 200))
            if sf.lang == "cpp":
                for c in node.named_children:
                    if c.type == "base_class_clause":
                        bases += re.findall(r"[A-Za-z_][A-Za-z0-9_:]*", _node_text(c, 200))
            if sf.lang == "rust" and t == "impl_item":
                tr = node.child_by_field_name("trait")
                if tr is not None:
                    bases.append(_node_text(tr, 60))
            bases = [b for b in bases if b not in
                     ("public", "private", "protected", "virtual", "extends", "implements", "object")][:6]
            cls = RawUnit(kind="class", name=nm, qname=qn,
                          start_line=node.start_point[0] + 1,
                          end_line=node.end_point[0] + 1,
                          parent_qname=parent_unit.qname,
                          meta={"bases": bases, "kind_detail": t})
            if sf.lang == "python":
                doc = _py_docstring(node.child_by_field_name("body"))
                if doc:
                    cls.meta["docstring"] = doc
            res.units.append(cls)
            new_prefix = nm if t == "impl_item" and nm.startswith("impl ") else nm
            if new_prefix.startswith("impl "):
                m = re.search(r"for (\S+)$|impl (\S+)$", new_prefix)
                new_prefix = (m.group(1) or m.group(2)) if m else new_prefix
            for c in reversed(node.named_children):
                stack.append((c, cls, f"{prefix}{new_prefix}.", None))
            continue

        if is_fn:
            nm = _find_name(node, sf.lang)
            if nm is None and t == "variable_declarator":
                n = node.child_by_field_name("name")
                nm = _node_text(n, 120) if n is not None else None
            if sf.lang == "go" and t == "method_declaration":
                recv = _go_receiver(node)
                if recv and nm:
                    nm = f"{recv}.{nm}"
            if not nm:
                nm = f"fn@{node.start_point[0]+1}"
            if "::" in nm:                      # C++ out-of-line: Class::method
                cls_part, nm_short = nm.rsplit("::", 1)
                nm = f"{cls_part}.{nm_short}"
            base_qn = f"{sf.rel}::{prefix}{nm}"
            n_dup = seen_fn_names.get(base_qn, 0)
            seen_fn_names[base_qn] = n_dup + 1
            qn = base_qn if n_dup == 0 else f"{base_qn}~{n_dup+1}"

            params = ""
            p = node.child_by_field_name("parameters")
            if p is None:
                val = node.child_by_field_name("value")
                if val is not None:
                    p = val.child_by_field_name("parameters")
            if p is None and sf.lang in ("c", "cpp"):
                d = node.child_by_field_name("declarator")
                while d is not None and d.type != "function_declarator":
                    d = d.child_by_field_name("declarator")
                if d is not None:
                    pp = d.child_by_field_name("parameters")
                    if pp is not None:
                        params = _node_text(pp, 160)
            if p is not None:
                params = _node_text(p, 160)

            fn = RawUnit(kind="function", name=nm, qname=qn,
                         start_line=node.start_point[0] + 1,
                         end_line=node.end_point[0] + 1,
                         parent_qname=parent_unit.qname,
                         meta={"params": params, "calls": [], "branches": 0,
                               "loops": 0, "returns": False})
            res.units.append(fn)

            body = node.child_by_field_name("body")
            if body is None:
                val = node.child_by_field_name("value")
                if val is not None:
                    body = val.child_by_field_name("body")
            if sf.lang == "python":
                doc = _py_docstring(body)
                if doc:
                    fn.meta["docstring"] = doc

            # scan the function subtree for calls / control flow / nested defs
            sub = [(c, fn) for c in node.named_children]
            while sub:
                sn, owner = sub.pop()
                st_ = sn.type
                if st_ in spec.calls:
                    cn = _call_name(sn, sf.lang)
                    if cn:
                        owner.meta.setdefault("calls", []).append(cn)
                elif st_ == "return_statement":
                    owner.meta["returns"] = True
                elif st_ in spec.compound:
                    key = "loops" if ("for" in st_ or "while" in st_ or "loop" in st_) else "branches"
                    owner.meta[key] = owner.meta.get(key, 0) + 1
                if st_ in spec.functions and sn.id != node.id:
                    nnm = _find_name(sn, sf.lang)
                    if nnm:      # named nested function => its own L1 unit
                        nqn = f"{qn}.{nnm}"
                        if nqn not in seen_fn_names:
                            seen_fn_names[nqn] = 1
                            nested = RawUnit(kind="function", name=nnm, qname=nqn,
                                             start_line=sn.start_point[0] + 1,
                                             end_line=sn.end_point[0] + 1,
                                             parent_qname=qn,
                                             meta={"params": "", "calls": [],
                                                   "branches": 0, "loops": 0,
                                                   "returns": False, "nested": True})
                            res.units.append(nested)
                            owner = nested
                for c in sn.named_children:
                    sub.append((c, owner))

            res.units.extend(_make_blocks(fn, body, spec, lines))
            continue

        # otherwise keep descending through transparent containers & top level
        if node == tree.root_node or t in spec.transparent or not node.is_named \
                or t.endswith("_statement") or t.endswith("_declaration") \
                or t in ("program", "module", "translation_unit", "source_file", "expression_statement"):
            for c in reversed(node.named_children):
                stack.append((c, parent_unit, prefix, enc_fn))

    return res


# =====================================================================
# regex fallback path (unrecognized grammar) — file + best-effort symbols
# =====================================================================

_FALLBACK_PATTERNS: dict[str, list[tuple[str, str]]] = {
    "ruby":    [(r"^\s*def\s+([\w.?!]+)", "function"), (r"^\s*(?:class|module)\s+(\w+)", "class")],
    "php":     [(r"^\s*(?:public|private|protected|static|\s)*function\s+(\w+)", "function"),
                (r"^\s*(?:abstract\s+|final\s+)?class\s+(\w+)", "class")],
    "csharp":  [(r"^\s*(?:public|private|protected|internal|static|async|override|virtual|\s)+[\w<>\[\],\s]+\s(\w+)\s*\(", "function"),
                (r"^\s*(?:public|internal|\s)*(?:class|interface|struct|record)\s+(\w+)", "class")],
    "swift":   [(r"^\s*(?:public|private|internal|open|\s)*func\s+(\w+)", "function"),
                (r"^\s*(?:public|open|\s)*(?:class|struct|enum|protocol)\s+(\w+)", "class")],
    "kotlin":  [(r"^\s*(?:public|private|internal|suspend|\s)*fun\s+(?:[\w<>.]+\.)?(\w+)", "function"),
                (r"^\s*(?:data\s+|sealed\s+|abstract\s+)?(?:class|interface|object)\s+(\w+)", "class")],
    "scala":   [(r"^\s*def\s+(\w+)", "function"), (r"^\s*(?:case\s+)?(?:class|object|trait)\s+(\w+)", "class")],
    "shell":   [(r"^\s*(?:function\s+)?([A-Za-z_][\w]*)\s*\(\)\s*\{?", "function")],
    "lua":     [(r"^\s*(?:local\s+)?function\s+([\w.:]+)", "function")],
    "perl":    [(r"^\s*sub\s+(\w+)", "function")],
    "elixir":  [(r"^\s*defp?\s+(\w+)", "function"), (r"^\s*defmodule\s+([\w.]+)", "class")],
    "r":       [(r"^\s*([\w.]+)\s*(?:<-|=)\s*function", "function")],
    "dart":    [(r"^\s*(?:[\w<>\[\]?]+\s+)?(\w+)\s*\([^;]*\)\s*(?:async\s*)?\{", "function"),
                (r"^\s*(?:abstract\s+)?class\s+(\w+)", "class")],
    "sql":     [(r"^\s*create\s+(?:or\s+replace\s+)?(?:function|procedure)\s+([\w.]+)", "function")],
    "zig":     [(r"^\s*(?:pub\s+)?fn\s+(\w+)", "function")],
    "vue":     [], "svelte": [], "haskell": [], "ocaml": [], "erlang": [],
}


def _parse_fallback(sf: SourceFile) -> ParseResult:
    res = ParseResult(file=sf, parsed_with="fallback")
    lines = sf.text.splitlines()
    res.units.append(RawUnit(kind="file", name=sf.rel.rsplit("/", 1)[-1], qname=sf.rel,
                             start_line=1, end_line=max(1, len(lines)),
                             parent_qname=None, meta={"lang": sf.lang, "loc": sf.loc}))
    pats = [(re.compile(p, re.IGNORECASE if sf.lang == "sql" else 0), kind)
            for p, kind in _FALLBACK_PATTERNS.get(sf.lang, [])]
    if not pats:
        return res
    found: list[tuple[int, str, str]] = []
    for i, line in enumerate(lines, 1):
        for rx, kind in pats:
            m = rx.match(line)
            if m:
                found.append((i, m.group(1), kind))
                break
    seen: dict[str, int] = {}
    for idx, (line_no, name, kind) in enumerate(found):
        end = (found[idx + 1][0] - 1) if idx + 1 < len(found) else len(lines)
        qn = f"{sf.rel}::{name}"
        n = seen.get(qn, 0)
        seen[qn] = n + 1
        if n:
            qn = f"{qn}~{n+1}"
        res.units.append(RawUnit(kind=kind, name=name, qname=qn,
                                 start_line=line_no, end_line=max(line_no, end),
                                 parent_qname=sf.rel,
                                 meta={"approximate": True}))
    # naive imports for fallback langs
    for i, line in enumerate(lines[:200], 1):
        if re.match(r"^\s*(require|import|use|include|source)\b", line):
            res.imports.append({"raw": line.strip()[:300], "line": i})
    return res


# =====================================================================

def parse_file(sf: SourceFile) -> ParseResult:
    parser = get_parser(sf.lang)
    if parser is not None:
        try:
            return _parse_treesitter(sf, parser)
        except Exception:
            pass   # fall through to regex rather than losing the file
    return _parse_fallback(sf)
