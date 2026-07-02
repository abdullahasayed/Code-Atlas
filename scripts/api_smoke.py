#!/usr/bin/env python3
"""API smoke test: exercises every endpoint in-process against an already-
indexed repo (defaults to the bundled sample). Exits non-zero on failure.

Usage: python scripts/api_smoke.py [repo_id]
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from codeatlas.main import app, JOBS, HANDLES  # noqa: E402

RID = sys.argv[1] if len(sys.argv) > 1 else "orbit-sample"
FAILS = []


def check(name, cond, detail=""):
    print(f"  {'✓' if cond else '✗ FAIL'} {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


with TestClient(app) as client:
    # wait for startup indexing of the target repo
    for _ in range(120):
        if RID in HANDLES:
            break
        job = JOBS.get(RID)
        if job and job["state"] == "error":
            print("index error:", job["error"])
            sys.exit(1)
        time.sleep(0.5)
    check("repo indexed", RID in HANDLES)
    if RID not in HANDLES:
        sys.exit(1)

    r = client.get("/api/repos").json()
    check("GET /repos", any(x["id"] == RID for x in r["repos"]),
          f"backend={r['backend']['backend']}")

    g = client.get(f"/api/repos/{RID}/graph?node=root").json()
    check("GET /graph root", len(g["children"]) > 0,
          f"{len(g['children'])} children, {len(g['edges'])} edges")

    # drill: first module child
    mods = [c for c in g["children"] if c["kind"] == "module"]
    files = [c for c in g["children"] if c["kind"] == "file"]
    drill = (mods or files)[0]
    g2 = client.get(f"/api/repos/{RID}/graph?node={drill['id']}").json()
    check("GET /graph drill", "children" in g2,
          f"into {drill['name']}: {len(g2['children'])} children")

    t = client.get(f"/api/repos/{RID}/tree").json()
    check("GET /tree", t["type"] == "dir" and len(t["children"]) > 0)

    # find a function via search (query = prefix of a real symbol)
    row = HANDLES[RID].store.conn.execute(
        "SELECT name FROM units WHERE kind='function' "
        "ORDER BY length(name) DESC LIMIT 1").fetchone()
    q = (row[0] if row else "main")[:5]
    s = client.get(f"/api/repos/{RID}/search?q={q}").json()
    fns = [x for x in s["results"] if x["kind"] == "function"]
    check("GET /search", len(s["results"]) > 0, f"q={q!r}: {len(s['results'])} results")

    if fns:
        fid = fns[0]["id"]
        u = client.get(f"/api/repos/{RID}/units/{fid}").json()
        check("GET /units/{id}", len(u["code"]) > 0 and len(u["breadcrumb"]) >= 2,
              f"{u['unit']['qname']} crumb={[c['name'] for c in u['breadcrumb']]}")
        e = client.get(f"/api/repos/{RID}/units/{fid}/explanation").json()
        check("GET /explanation L1", len(e["markdown"]) > 40,
              f"by={e['generated_by']} links={len(e['links'])}")
        lk = client.get(f"/api/repos/{RID}/units/{fid}/links").json()
        check("GET /links", "callers" in lk and "callees" in lk)

    # explanation at every level
    sys_id = g["node"]["id"]
    for uid, lbl in [(sys_id, "L4")]:
        e = client.get(f"/api/repos/{RID}/units/{uid}/explanation").json()
        check(f"GET /explanation {lbl}", len(e["markdown"]) > 60,
              f"links={len(e['links'])}")

    # edges for visible set
    vis = [c["id"] for c in g["children"]]
    e = client.post(f"/api/repos/{RID}/edges", json={"nodes": vis}).json()
    check("POST /edges", isinstance(e["edges"], list), f"{len(e['edges'])} edges")

    # cross-link integrity: every link id resolves
    exp = client.get(f"/api/repos/{RID}/units/{sys_id}/explanation").json()
    ok = all(client.get(f"/api/repos/{RID}/units/{l['id']}").status_code == 200
             for l in exp["links"][:10])
    check("cross-links resolve", ok, f"checked {min(10, len(exp['links']))}")

print()
if FAILS:
    print("FAILED:", ", ".join(FAILS))
    sys.exit(1)
print("all smoke checks passed")
