"""Indexing pipeline: walk → parse → persist units → derive hierarchy →
resolve relationships → write meta. Streams file-by-file (units are committed
in batches) so large repos index incrementally with live progress and bounded
memory: only the light symbol/link tables stay in RAM, never the block units.
"""
from __future__ import annotations

import hashlib
import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Callable, Optional

from . import config
from .ingest import IngestError, resolve_source, slugify, walk_repo
from .linker import LinkContext, resolve_call, resolve_import
from .parsing import parse_file
from .store import Store

LEVELS = {"system": 4, "module": 3, "external": 3, "file": 2, "class": 2,
          "function": 1, "block": 0}

ProgressCB = Callable[[str, int, int, str], None]


def uid(repo_id: str, kind: str, qname: str) -> str:
    return hashlib.sha1(f"{repo_id}|{kind}|{qname}".encode()).hexdigest()[:16]


def _h(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def index_repo(source: str, repo_id: Optional[str] = None,
               display_name: Optional[str] = None,
               progress: Optional[ProgressCB] = None,
               skip_extra: Optional[set[str]] = None) -> str:
    cb = progress or (lambda *a: None)
    root, name = resolve_source(source, progress=cb)
    display_name = display_name or name
    repo_id = repo_id or slugify(display_name)

    db_path = config.INDEX_DIR / f"{repo_id}.db"
    if db_path.exists():
        try:
            db_path.unlink()
            for ext in ("-wal", "-shm", "-journal"):
                p = Path(str(db_path) + ext)
                if p.exists():
                    p.unlink()
        except OSError:
            pass  # fall through: wipe tables instead (delete-restricted mounts)
    store = Store(db_path)
    store.init_schema()
    for table in ("units", "edges", "meta"):
        store.conn.execute(f"DELETE FROM {table}")
    store.commit()
    store.set_meta("status", "indexing")
    store.set_meta("repo", {"id": repo_id, "name": display_name,
                            "source": source, "root": str(root)})

    cb("walking", 0, 0, "Scanning files…")
    files = list(walk_repo(root, progress=cb, skip_extra=skip_extra))
    total = len(files)
    if total == 0:
        store.set_meta("status", "error")
        store.set_meta("error", "No source files found to index.")
        raise IngestError("No source files found to index.")

    ctx = LinkContext()
    funcs: list[tuple] = []      # (fn_id, rel, class_id, calls, qname)
    classes: list[tuple] = []    # (cls_id, rel, bases, name)
    dir_files: dict[str, list[dict]] = defaultdict(list)  # dir -> [{id,hash,loc,lang}]
    lang_loc: dict[str, int] = defaultdict(int)
    parsed_stats = {"tree-sitter": 0, "fallback": 0}
    n_errors = 0

    sys_id = uid(repo_id, "system", "")

    def module_id_for_dir(d: str) -> str:
        return uid(repo_id, "module", d) if d else sys_id

    # ---------------------------------------------------------- parse loop
    for i, sf in enumerate(files):
        if i % 20 == 0:
            cb("parsing", i, total, f"Parsing {sf.rel}")
        try:
            pr = parse_file(sf)
        except Exception:
            n_errors += 1
            continue
        parsed_stats[pr.parsed_with] = parsed_stats.get(pr.parsed_with, 0) + 1
        lang_loc[sf.lang] += sf.loc
        lines = sf.text.splitlines()

        d = sf.rel.rsplit("/", 1)[0] if "/" in sf.rel else ""
        file_id = uid(repo_id, "file", sf.rel)
        qn2id: dict[str, tuple[str, str]] = {sf.rel: ("file", file_id)}
        rows = []
        for u in pr.units:
            u_id = uid(repo_id, u.kind, u.qname)
            qn2id[u.qname] = (u.kind, u_id)
            if u.kind == "file":
                parent = module_id_for_dir(d)
                span_text = sf.text
                u.meta["parsed_with"] = pr.parsed_with
                u.meta["imports_raw"] = [im["raw"] for im in pr.imports[:60]]
            else:
                pk = qn2id.get(u.parent_qname or sf.rel)
                parent = pk[1] if pk else file_id
                span_text = "\n".join(lines[u.start_line - 1: u.end_line])
            h = _h(span_text)
            rows.append((u_id, LEVELS[u.kind], u.kind, u.name, u.qname, sf.rel,
                         sf.lang, u.start_line, u.end_line, parent, h,
                         json.dumps(u.meta)))
            if u.kind == "function":
                pk = qn2id.get(u.parent_qname or "")
                class_id = pk[1] if pk and pk[0] == "class" else None
                short = u.name.split(".")[-1]
                ctx.register_symbol(short, u_id, sf.rel, class_id, "function")
                funcs.append((u_id, sf.rel, class_id, u.meta.get("calls", []), u.qname))
            elif u.kind == "class":
                ctx.register_symbol(u.name.split(".")[-1], u_id, sf.rel, None, "class")
                classes.append((u_id, sf.rel, u.meta.get("bases", []), u.name))
        store.insert_units(rows)
        if i % 50 == 0:
            store.commit()

        ctx.register_file(sf.rel, file_id, sf.lang)
        ctx.imports_raw[sf.rel] = pr.imports
        dir_files[d].append({"id": file_id, "hash": rows[0][10], "loc": sf.loc,
                             "lang": sf.lang, "rel": sf.rel})
    store.commit()

    # ---------------------------------------------------------- hierarchy
    cb("linking", 0, 0, "Deriving module hierarchy…")
    dirs: set[str] = set()
    for d in dir_files:
        parts = d.split("/") if d else []
        for k in range(1, len(parts) + 1):
            dirs.add("/".join(parts[:k]))

    # transitive rollups
    mod_files: dict[str, int] = defaultdict(int)
    mod_loc: dict[str, int] = defaultdict(int)
    mod_langs: dict[str, set] = defaultdict(set)
    mod_hashes: dict[str, list[str]] = defaultdict(list)
    for d, fl in dir_files.items():
        parts = d.split("/") if d else []
        for f in fl:
            for k in range(1, len(parts) + 1):
                a = "/".join(parts[:k])
                mod_files[a] += 1
                mod_loc[a] += f["loc"]
                mod_langs[a].add(f["lang"])
                mod_hashes[a].append(f["hash"])

    mod_rows = []
    for d in sorted(dirs):
        parent_dir = d.rsplit("/", 1)[0] if "/" in d else ""
        mod_rows.append((
            module_id_for_dir(d), 3, "module", d.rsplit("/", 1)[-1], d, d, None,
            0, 0, module_id_for_dir(parent_dir),
            _h("".join(sorted(mod_hashes[d]))),
            json.dumps({"file_count": mod_files[d], "loc": mod_loc[d],
                        "langs": sorted(mod_langs[d]),
                        "direct_files": len(dir_files.get(d, []))}),
        ))
    total_loc = sum(lang_loc.values())
    top_hashes = [r[10] for r in mod_rows if "/" not in r[4]] + \
                 [f["hash"] for f in dir_files.get("", [])]
    mod_rows.append((
        sys_id, 4, "system", display_name, "", "", None, 0, 0, None,
        _h("".join(sorted(top_hashes))),
        json.dumps({"file_count": total, "loc": total_loc,
                    "langs": {k: v for k, v in sorted(lang_loc.items(),
                                                      key=lambda kv: -kv[1])},
                    "source": source}),
    ))
    store.insert_units(mod_rows)
    store.commit()

    # ---------------------------------------------------------- imports
    cb("linking", 0, 0, "Resolving imports…")
    edge_triples: list[tuple[str, str, str]] = []
    ext_units: dict[str, str] = {}
    for rel, imps in ctx.imports_raw.items():
        src_id = ctx.file_ids[rel]
        for im in imps:
            hit, ext = resolve_import(ctx, rel, im["raw"])
            if hit and hit != rel:
                ctx.file_imports[rel].add(hit)
                edge_triples.append((src_id, ctx.file_ids[hit], "imports"))
            elif ext:
                ctx.file_externals[rel].add(ext)
                if ext not in ext_units:
                    ext_units[ext] = uid(repo_id, "external", f"ext:{ext}")
                edge_triples.append((src_id, ext_units[ext], "imports"))
    if ext_units:
        store.insert_units([
            (eid, 3, "external", pkg, f"ext:{pkg}", "", None, 0, 0, None,
             _h(pkg), json.dumps({"external": True}))
            for pkg, eid in ext_units.items()])

    # ---------------------------------------------------------- calls & inherits
    cb("linking", 0, len(funcs), "Resolving calls…")
    for j, (fn_id, rel, class_id, calls, _qn) in enumerate(funcs):
        if j % 500 == 0:
            cb("linking", j, len(funcs), "Resolving calls…")
        for cname in calls:
            tgt = resolve_call(ctx, cname, rel, class_id)
            if tgt and tgt != fn_id:
                edge_triples.append((fn_id, tgt, "calls"))
    for cls_id, rel, bases, _name in classes:
        for b in bases:
            short = b.split(".")[-1].split("::")[-1]
            cands = [c for c in ctx.symbols.get(short, ()) if c[3] == "class"]
            same_file = [c for c in cands if c[1] == rel]
            pick = same_file[0] if same_file else (cands[0] if len(cands) == 1 else None)
            if pick and pick[0] != cls_id:
                edge_triples.append((cls_id, pick[0], "inherits"))

    store.add_edges(edge_triples)
    store.commit()

    # ---------------------------------------------------------- finalize
    counts = store.counts()
    store.set_meta("stats", {
        "counts": counts, "langs": dict(lang_loc), "loc": total_loc,
        "parsed": parsed_stats, "parse_errors": n_errors,
        "edges": len(edge_triples), "indexed_at": time.time(),
    })
    store.set_meta("status", "ready")
    cb("done", total, total, "Index ready")
    return repo_id
