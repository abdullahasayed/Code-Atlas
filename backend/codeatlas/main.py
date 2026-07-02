"""CodeAtlas HTTP API + static frontend server.

Endpoints (all JSON under /api):
  GET  /api/repos                          list repos + indexing jobs
  POST /api/repos {source}                 index a git URL / local path (async)
  POST /api/repos/{rid}/reindex            re-index
  GET  /api/repos/{rid}/status             indexing progress
  GET  /api/repos/{rid}/tree               nested file tree
  GET  /api/repos/{rid}/graph?node=root|id semantic-zoom children + edges
  POST /api/repos/{rid}/edges {nodes:[]}   edges aggregated to a visible set
  GET  /api/repos/{rid}/units/{uid}        unit meta + source + breadcrumb
  GET  /api/repos/{rid}/units/{uid}/explanation[?force=1]
  GET  /api/repos/{rid}/units/{uid}/links  callers/callees/imports/…
  GET  /api/repos/{rid}/search?q=
  GET  /api/backend                        active LLM backend info

Sync (def) endpoints on purpose: FastAPI runs them in a threadpool, so a slow
LLM call never blocks the event loop.
"""
from __future__ import annotations

import threading
import traceback
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config
from .explain import DiskCache, ExplainService, backend_info, get_explainer
from .indexer import index_repo
from .ingest import IngestError, slugify
from .store import Store

app = FastAPI(title="CodeAtlas", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                   allow_headers=["*"])

# ---------------------------------------------------------------- registry

class RepoHandle:
    def __init__(self, rid: str, db_path: Path):
        self.id = rid
        self.store = Store(db_path)
        meta = self.store.get_meta("repo") or {}
        self.name = meta.get("name", rid)
        self.source = meta.get("source", "")
        self.root = Path(meta.get("root", "."))
        self.svc = ExplainService(self.store, self.root,
                                  DiskCache(config.CACHE_DIR), get_explainer)
        self._pmap: Optional[dict] = None
        self._edges: Optional[list] = None
        self._tree = None
        self._lock = threading.Lock()

    @property
    def pmap(self) -> dict:
        with self._lock:
            if self._pmap is None:
                self._pmap = self.store.parent_map()
            return self._pmap

    @property
    def edges(self) -> list:
        with self._lock:
            if self._edges is None:
                self._edges = self.store.all_edges()
            return self._edges

    def invalidate(self):
        with self._lock:
            self._pmap = None
            self._edges = None
            self._tree = None


HANDLES: dict[str, RepoHandle] = {}
JOBS: dict[str, dict] = {}   # rid -> progress
_JOBS_LOCK = threading.Lock()


def _load_existing():
    """Adopt existing indexes — but only if their source still exists on this
    machine (indexes embed absolute paths, so a moved folder or a database
    copied from elsewhere must be re-indexed, which startup() triggers for
    the built-ins and we trigger here for cloned URLs)."""
    from .ingest import GIT_URL_RE
    for db in sorted(config.INDEX_DIR.glob("*.db")):
        rid = db.stem
        try:
            h = RepoHandle(rid, db)
            if h.store.get_meta("status") != "ready":
                continue
            if h.root.exists():
                HANDLES[rid] = h
            elif rid not in ("orbit-sample", "codeatlas-self") and \
                    GIT_URL_RE.match(h.source or ""):
                _start_index_job(h.source, rid, h.name)   # re-clone & re-index
        except Exception:
            continue


def _start_index_job(source: str, rid: str, name: Optional[str] = None,
                     skip_extra: Optional[set] = None):
    with _JOBS_LOCK:
        if rid in JOBS and JOBS[rid]["state"] not in ("done", "error"):
            return  # already running
        JOBS[rid] = {"state": "starting", "done": 0, "total": 0,
                     "message": "Starting…", "error": None}

    def cb(phase, done, total, message):
        JOBS[rid].update(state=phase, done=done, total=total, message=message)

    def work():
        try:
            index_repo(source, repo_id=rid, display_name=name, progress=cb,
                       skip_extra=skip_extra)
            HANDLES.pop(rid, None)
            HANDLES[rid] = RepoHandle(rid, config.INDEX_DIR / f"{rid}.db")
            JOBS[rid].update(state="done", message="Ready")
        except IngestError as e:
            JOBS[rid].update(state="error", error=str(e), message=str(e))
        except Exception as e:
            traceback.print_exc()
            JOBS[rid].update(state="error", error=f"{type(e).__name__}: {e}",
                             message="Indexing failed")

    threading.Thread(target=work, daemon=True, name=f"index-{rid}").start()


@app.on_event("startup")
def startup():
    _load_existing()
    if config.SAMPLE_REPO.exists() and "orbit-sample" not in HANDLES:
        _start_index_job(str(config.SAMPLE_REPO), "orbit-sample", "Orbit (sample)")
    if "codeatlas-self" not in HANDLES and config.ROOT.exists():
        _start_index_job(str(config.ROOT), "codeatlas-self", "CodeAtlas (this app)",
                         skip_extra={"data", "sample_repo", "dist"})


def _handle(rid: str) -> RepoHandle:
    h = HANDLES.get(rid)
    if h is None:
        raise HTTPException(404, f"Unknown repo '{rid}'")
    return h


def _unit_or_404(h: RepoHandle, uid: str) -> dict:
    u = h.store.get_unit(uid)
    if u is None:
        raise HTTPException(404, f"Unknown unit '{uid}'")
    return u


def _brief(u: dict, child_count: int = 0) -> dict:
    m = u.get("meta") or {}
    return {"id": u["id"], "name": u["name"], "kind": u["kind"],
            "level": u["level"], "qname": u["qname"], "path": u["path"],
            "lang": u.get("lang"),
            "loc": m.get("loc") or max(0, (u.get("end_line") or 0) - (u.get("start_line") or 0) + 1),
            "start_line": u.get("start_line"), "end_line": u.get("end_line"),
            "child_count": child_count,
            "file_count": m.get("file_count"),
            "docstring": (m.get("docstring") or "")[:160] or None}


# ---------------------------------------------------------------- repos

class RepoReq(BaseModel):
    source: str
    name: Optional[str] = None


@app.get("/api/repos")
def list_repos():
    out = []
    for rid, h in HANDLES.items():
        stats = h.store.get_meta("stats") or {}
        out.append({"id": rid, "name": h.name, "source": h.source,
                    "state": "ready",
                    "counts": stats.get("counts", {}),
                    "langs": stats.get("langs", {}),
                    "sample": rid == "orbit-sample"})
    for rid, job in JOBS.items():
        if rid not in HANDLES and job["state"] != "done":
            out.append({"id": rid, "name": rid, "source": "", "state": job["state"],
                        "counts": {}, "langs": {}, "sample": False})
    order = {"orbit-sample": 0, "codeatlas-self": 1}
    out.sort(key=lambda r: (order.get(r["id"], 2), r["name"]))
    return {"repos": out, "backend": backend_info()}


@app.post("/api/repos")
def add_repo(req: RepoReq):
    source = req.source.strip()
    if not source:
        raise HTTPException(400, "source is required")
    rid = slugify(req.name or source.rstrip("/").split("/")[-1].removesuffix(".git"))
    if rid in ("orbit-sample", "codeatlas-self"):
        rid += "-2"
    _start_index_job(source, rid, req.name)
    return {"id": rid}


@app.post("/api/repos/{rid}/reindex")
def reindex(rid: str):
    h = _handle(rid)
    skip = {"data", "sample_repo", "dist"} if rid == "codeatlas-self" else None
    _start_index_job(str(h.root) if h.root.exists() else h.source, rid, h.name,
                     skip_extra=skip)
    return {"id": rid}


@app.get("/api/repos/{rid}/status")
def status(rid: str):
    job = JOBS.get(rid)
    if job:
        return job
    if rid in HANDLES:
        return {"state": "done", "done": 1, "total": 1, "message": "Ready",
                "error": None}
    raise HTTPException(404, f"Unknown repo '{rid}'")


@app.get("/api/backend")
def backend():
    return backend_info()


# ---------------------------------------------------------------- tree

@app.get("/api/repos/{rid}/tree")
def tree(rid: str):
    h = _handle(rid)
    if h._tree is not None:
        return h._tree
    files = h.store.all_files()
    root: dict = {"name": h.name, "type": "dir", "path": "", "children": {}}
    for f in files:
        parts = f["path"].split("/")
        node = root
        for i, part in enumerate(parts[:-1]):
            node = node["children"].setdefault(
                part, {"name": part, "type": "dir",
                       "path": "/".join(parts[: i + 1]), "children": {}})
        node["children"][parts[-1]] = {
            "name": parts[-1], "type": "file", "path": f["path"],
            "unit_id": f["id"], "lang": f.get("lang"),
            "loc": (f.get("meta") or {}).get("loc", 0)}

    mod_ids = {u["qname"]: u["id"] for u in h.store.units_by_kind(("module",))}

    def finalize(node):
        if node["type"] == "dir":
            node["unit_id"] = mod_ids.get(node["path"])
            kids = sorted(node["children"].values(),
                          key=lambda c: (c["type"] != "dir", c["name"].lower()))
            node["children"] = [finalize(c) for c in kids]
        return node

    h._tree = finalize(root)
    return h._tree


# ---------------------------------------------------------------- graph

def _visible_ancestor(pmap: dict, visible: set, uid: str,
                      memo: dict) -> Optional[str]:
    seen = []
    cur = uid
    hops = 0
    while cur is not None and hops < 64:
        if cur in memo:
            res = memo[cur]
            break
        if cur in visible:
            res = cur
            break
        seen.append(cur)
        cur = pmap.get(cur)
        hops += 1
    else:
        res = None
    if cur is None:
        res = None
    for s in seen:
        memo[s] = res
    return res


def _aggregate_edges(h: RepoHandle, visible: set) -> list[dict]:
    pmap = h.pmap
    memo: dict = {}
    agg: dict[tuple, int] = {}
    kinds: dict[tuple, set] = {}
    for src, dst, kind, count in h.edges:
        a = _visible_ancestor(pmap, visible, src, memo)
        b = _visible_ancestor(pmap, visible, dst, memo)
        if a is None or b is None or a == b:
            continue
        agg[(a, b)] = agg.get((a, b), 0) + count
        kinds.setdefault((a, b), set()).add(kind)
    return [{"src": a, "dst": b, "count": n,
             "kinds": sorted(kinds[(a, b)])}
            for (a, b), n in sorted(agg.items(), key=lambda kv: -kv[1])[:800]]


def _system_unit(h: RepoHandle) -> dict:
    r = h.store.conn.execute(
        "SELECT id FROM units WHERE kind='system' LIMIT 1").fetchone()
    if not r:
        raise HTTPException(500, "index has no system unit")
    return h.store.get_unit(r[0])


@app.get("/api/repos/{rid}/graph")
def graph(rid: str, node: str = "root"):
    h = _handle(rid)
    unit = _system_unit(h) if node == "root" else _unit_or_404(h, node)

    # descend through single-child module chains (e.g. lone src/ wrapper)
    chain = [unit]
    children = [c for c in h.store.children(unit["id"]) if c["kind"] != "block"]
    while len(children) == 1 and children[0]["kind"] == "module":
        chain.append(children[0])
        children = [c for c in h.store.children(children[0]["id"])
                    if c["kind"] != "block"]

    counts = h.store.child_counts([c["id"] for c in children])
    briefs = [_brief(c, counts.get(c["id"], 0)) for c in children]
    # blocks don't appear on the canvas: zero out fn child counts
    for b, c in zip(briefs, children):
        if c["kind"] == "function":
            b["child_count"] = len([k for k in h.store.children(c["id"])
                                    if k["kind"] == "function"])
    visible = {c["id"] for c in children}
    edges = _aggregate_edges(h, visible) if visible else []
    return {"node": _brief(chain[-1]),
            "chain": [_brief(c) for c in chain],
            "children": briefs, "edges": edges}


class EdgesReq(BaseModel):
    nodes: list[str]


@app.post("/api/repos/{rid}/edges")
def edges_for_set(rid: str, req: EdgesReq):
    h = _handle(rid)
    visible = set(req.nodes[:3000])
    return {"edges": _aggregate_edges(h, visible)}


# ---------------------------------------------------------------- units

@app.get("/api/repos/{rid}/units/{uid}")
def unit(rid: str, uid: str):
    h = _handle(rid)
    u = _unit_or_404(h, uid)
    code = h.svc.unit_code(u)
    if len(code) > 200_000:
        code = code[:200_000] + "\n… (truncated)"
    kids = [c for c in h.store.children(u["id"])]
    counts = h.store.child_counts([c["id"] for c in kids])
    crumbs: list[dict] = []
    cur = u
    hops = 0
    while cur is not None and hops < 32:
        crumbs.append(_brief(cur))
        cur = h.store.get_unit(cur["parent_id"]) if cur.get("parent_id") else None
        hops += 1
    crumbs.reverse()
    return {"unit": _brief(u), "meta": u.get("meta") or {}, "code": code,
            "children": [_brief(c, counts.get(c["id"], 0)) for c in kids],
            "breadcrumb": crumbs}


@app.get("/api/repos/{rid}/units/{uid}/explanation")
def explanation(rid: str, uid: str, force: bool = False):
    h = _handle(rid)
    _unit_or_404(h, uid)
    try:
        return h.svc.get_explanation(uid, force=force)
    except KeyError:
        raise HTTPException(404, f"Unknown unit '{uid}'")


@app.get("/api/repos/{rid}/units/{uid}/links")
def links(rid: str, uid: str):
    h = _handle(rid)
    u = _unit_or_404(h, uid)
    n = h.svc._neighbors(u["id"])
    kids = [c for c in h.store.children(u["id"]) if c["kind"] != "block"]
    parent = h.store.get_unit(u["parent_id"]) if u.get("parent_id") else None
    return {**{k: v for k, v in n.items() if k != "externals"},
            "externals": n.get("externals", []),
            "parent": _brief(parent) if parent else None,
            "children": [_brief(c) for c in kids[:100]]}


@app.get("/api/repos/{rid}/search")
def search(rid: str, q: str = ""):
    h = _handle(rid)
    q = q.strip()
    if len(q) < 2:
        return {"results": []}
    return {"results": [_brief(u) for u in h.store.search(q, 50)]}


# ---------------------------------------------------------------- static UI

if config.FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=config.FRONTEND_DIST / "assets"),
              name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str = ""):
        f = config.FRONTEND_DIST / full_path
        if full_path and f.is_file():
            return FileResponse(f)
        return FileResponse(config.FRONTEND_DIST / "index.html")
else:  # dev without a built frontend
    @app.get("/", include_in_schema=False)
    def no_ui():
        return {"note": "frontend/dist not built — run `npm run build` in frontend/, "
                        "or use the Vite dev server (npm run dev)"}
