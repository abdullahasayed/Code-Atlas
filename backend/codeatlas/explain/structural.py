"""Offline structural explainer: produces genuinely useful explanations from
AST-derived facts alone — no network, no keys. It is the guaranteed floor of
the app; live LLM backends transparently replace its cached output.
"""
from __future__ import annotations

from .base import Explanation, Explainer

MAX_LIST = 8


def _links(items: list[dict], limit: int = MAX_LIST) -> str:
    shown = [f"[[{it['id']}|`{it['name']}`]]" for it in items[:limit]]
    extra = len(items) - limit
    return ", ".join(shown) + (f" and {extra} more" if extra > 0 else "")


def _plural(n: int, word: str) -> str:
    if n == 1:
        return f"1 {word}"
    if word.endswith(("ch", "sh", "s", "x")):
        return f"{n} {word}es"
    return f"{n} {word}s"


class StructuralExplainer(Explainer):
    name = "structural"
    is_llm = False

    def explain(self, unit: dict, context: dict, level: int) -> Explanation:
        fn = {0: self._block, 1: self._function, 2: self._file_or_class,
              3: self._module, 4: self._system}[level]
        md = fn(unit, context)
        return Explanation(markdown=md, generated_by="structural", model=None,
                           level=level, unit_qname=unit["qname"])

    # ---------------------------------------------------------------- L0
    def _block(self, u: dict, ctx: dict) -> str:
        parent = ctx.get("parent")
        lines = u["end_line"] - u["start_line"] + 1
        first = (u.get("name") or "").strip()
        parts = []
        where = f" of [[{parent['id']}|`{parent['name']}`]]" if parent else ""
        parts.append(f"Statement group (lines {u['start_line']}–{u['end_line']}){where}, "
                     f"{_plural(lines, 'line')} long.")
        kw = first.split("(")[0].split(" ")[0].rstrip(":") if first else ""
        control = {"if": "Conditional branch", "elif": "Conditional branch",
                   "else": "Fallback branch", "for": "Loop", "while": "Loop",
                   "try": "Error-handling section", "switch": "Multi-way branch",
                   "match": "Pattern-match branch", "with": "Managed-resource section",
                   "return": "Return path", "loop": "Loop"}
        if kw in control:
            parts.append(f"{control[kw]} starting with `{first[:80]}`.")
        elif first:
            parts.append(f"Begins with `{first[:80]}`.")
        calls = ctx.get("block_calls") or []
        if calls:
            parts.append("Invokes " + ", ".join(f"`{c}`" for c in calls[:6]) +
                         ("…" if len(calls) > 6 else "") + ".")
        parts.append("*Structural summary — configure an LLM backend for a line-by-line "
                     "explanation of this block.*")
        return "\n\n".join(parts)

    # ---------------------------------------------------------------- L1
    def _function(self, u: dict, ctx: dict) -> str:
        m = u.get("meta", {})
        parent = ctx.get("parent")
        lines = u["end_line"] - u["start_line"] + 1
        sig = (m.get("params") or "").replace("\n", " ")
        sig = " ".join(sig.split())
        head = f"### `{u['name']}`\n\n"
        s = []
        kindword = "Method" if parent and parent.get("kind") == "class" else "Function"
        loc_txt = f"{_plural(lines, 'line')}, lines {u['start_line']}–{u['end_line']}"
        if parent:
            s.append(f"{kindword} of [[{parent['id']}|`{parent['name']}`]] ({loc_txt}).")
        else:
            s.append(f"{kindword} ({loc_txt}).")
        if m.get("docstring"):
            s.append(f"Its docstring says: *“{m['docstring']}”*")
        if sig and sig not in ("()", "( )"):
            s.append(f"Signature: `{u['name']}{sig[:140]}`.")
        traits = []
        if m.get("branches"):
            traits.append(_plural(m["branches"], "branch"))
        if m.get("loops"):
            traits.append(_plural(m["loops"], "loop"))
        if m.get("returns"):
            traits.append("returns a value")
        else:
            traits.append("no explicit return (likely used for its side effects)")
        s.append("Control flow: " + ", ".join(traits) + ".")
        callees, callers = ctx.get("callees") or [], ctx.get("callers") or []
        if callees:
            s.append(f"**Calls** {_links(callees)}.")
        unresolved = ctx.get("unresolved_calls") or []
        if unresolved:
            s.append("Also invokes external/library routines: " +
                     ", ".join(f"`{c}`" for c in unresolved[:6]) + ".")
        if callers:
            s.append(f"**Called by** {_links(callers)}.")
        elif not m.get("nested"):
            s.append("No internal callers were found — it is likely an entry point, "
                     "a public API, or invoked dynamically (routing tables, tests, reflection).")
        return head + "\n\n".join(s)

    # ---------------------------------------------------------------- L2
    def _file_or_class(self, u: dict, ctx: dict) -> str:
        if u["kind"] == "class":
            return self._class(u, ctx)
        m = u.get("meta", {})
        children = ctx.get("children") or []
        classes = [c for c in children if c["kind"] == "class"]
        fns = [c for c in children if c["kind"] == "function"]
        s = [f"### `{u['name']}`\n"]
        lang = (u.get("lang") or "unknown").capitalize()
        s.append(f"{lang} file, {_plural(m.get('loc', 0), 'line')} of code, "
                 f"in module [[{ctx['parent']['id']}|`{ctx['parent']['name']}`]]."
                 if ctx.get("parent") else f"{lang} file, {_plural(m.get('loc', 0), 'line')}.")
        if classes:
            s.append(f"Defines {_plural(len(classes), 'class')}: {_links(classes)}.")
        if fns:
            biggest = sorted(fns, key=lambda f: -(f.get("loc") or 0))[:MAX_LIST]
            s.append(f"Contains {_plural(len(fns), 'function')} — the largest are {_links(biggest)}.")
        if not classes and not fns:
            s.append("No functions or classes were detected — this file holds "
                     "configuration, data, markup, or top-level script code.")
        imports, imported_by = ctx.get("imports") or [], ctx.get("imported_by") or []
        if imports:
            s.append(f"**Depends on** {_links(imports)}.")
        ext = ctx.get("externals") or []
        if ext:
            s.append("External libraries used: " + ", ".join(f"`{e}`" for e in ext[:8]) + ".")
        if imported_by:
            s.append(f"**Used by** {_links(imported_by)} — changes here ripple to them.")
        if m.get("parsed_with") == "fallback":
            s.append("*This language has no bundled tree-sitter grammar, so symbols were "
                     "detected heuristically and may be incomplete.*")
        return "\n".join(s[:1]) + "\n" + "\n\n".join(s[1:])

    def _class(self, u: dict, ctx: dict) -> str:
        m = u.get("meta", {})
        methods = [c for c in (ctx.get("children") or []) if c["kind"] == "function"]
        s = [f"### `{u['name']}`\n"]
        lines = u["end_line"] - u["start_line"] + 1
        par = ctx.get("parent")
        s.append(f"Class spanning {_plural(lines, 'line')}"
                 + (f" in [[{par['id']}|`{par['name']}`]]" if par else "") + ".")
        if m.get("docstring"):
            s.append(f"Its docstring says: *“{m['docstring']}”*")
        inh = ctx.get("inherits") or []
        if inh:
            s.append(f"Inherits from {_links(inh)}.")
        elif m.get("bases"):
            s.append("Inherits from " + ", ".join(f"`{b}`" for b in m["bases"][:4]) +
                     " (defined outside this repo).")
        sub = ctx.get("inherited_by") or []
        if sub:
            s.append(f"Subclassed by {_links(sub)}.")
        if methods:
            s.append(f"Exposes {_plural(len(methods), 'method')}: {_links(methods, 10)}.")
        callers = ctx.get("callers") or []
        if callers:
            s.append(f"Instantiated or referenced by {_links(callers)}.")
        return "\n".join(s[:1]) + "\n" + "\n\n".join(s[1:])

    # ---------------------------------------------------------------- L3
    def _module(self, u: dict, ctx: dict) -> str:
        m = u.get("meta", {})
        children = ctx.get("children") or []
        submods = [c for c in children if c["kind"] == "module"]
        files = [c for c in children if c["kind"] == "file"]
        s = [f"### `{u['name']}/`\n"]
        s.append(f"Module (directory `{u['qname']}/`) holding "
                 f"{_plural(m.get('file_count', len(files)), 'file')} and "
                 f"{_plural(m.get('loc', 0), 'line')} of code"
                 + (f" across {', '.join(m.get('langs', [])[:4])}" if m.get("langs") else "") + ".")
        if submods:
            s.append(f"Sub-modules: {_links(submods)}.")
        if files:
            key = sorted(files, key=lambda f: -(f.get("loc") or 0))[:MAX_LIST]
            s.append(f"Key files (by size): {_links(key)}.")
        dep, used = ctx.get("imports") or [], ctx.get("imported_by") or []
        if dep:
            s.append(f"**Depends on** {_links(dep)}.")
        if used:
            s.append(f"**Used by** {_links(used)}.")
        hot = ctx.get("hotspots") or []
        if hot:
            s.append("Most-referenced symbols inside: " + _links(hot) + ".")
        return "\n".join(s[:1]) + "\n" + "\n\n".join(s[1:])

    # ---------------------------------------------------------------- L4
    def _system(self, u: dict, ctx: dict) -> str:
        m = u.get("meta", {})
        children = ctx.get("children") or []
        mods = [c for c in children if c["kind"] == "module"]
        files = [c for c in children if c["kind"] == "file"]
        langs = m.get("langs") or {}
        total = sum(langs.values()) or 1
        lang_txt = ", ".join(f"{k} ({round(100 * v / total)}%)"
                             for k, v in list(langs.items())[:4])
        s = [f"## {u['name']}\n"]
        s.append(f"Codebase with {_plural(m.get('file_count', 0), 'source file')} and "
                 f"~{m.get('loc', 0):,} lines, written mainly in {lang_txt or 'mixed languages'}.")
        if mods:
            big = sorted(mods, key=lambda c: -(c.get("loc") or 0))
            s.append(f"It is organized into {_plural(len(mods), 'top-level module')}: "
                     f"{_links(big, 10)}.")
        if files:
            s.append(f"Root-level files: {_links(sorted(files, key=lambda f: -(f.get('loc') or 0)))}.")
        entries = ctx.get("entry_points") or []
        if entries:
            s.append(f"Likely entry points: {_links(entries)}.")
        hot = ctx.get("hotspots") or []
        if hot:
            s.append(f"The most heavily referenced units — good places to start reading — "
                     f"are {_links(hot)}.")
        ext = ctx.get("externals") or []
        if ext:
            s.append("Main external dependencies: " +
                     ", ".join(f"`{e}`" for e in ext[:10]) + ".")
        s.append("*Structural overview — configure an LLM backend (see README) for a "
                 "narrative architecture write-up.*")
        return "\n".join(s[:1]) + "\n" + "\n\n".join(s[1:])
