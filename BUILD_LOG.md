# CodeAtlas — Build Log

Autonomous overnight build, started 2026-07-01. This log records architecture decisions,
assumptions, tradeoffs, known limitations, and next steps.

## Architecture plan (decided up front)

**Backend** — Python 3.10+, FastAPI + uvicorn.
- Parsing: tree-sitter via the *official per-language wheel packages*
  (`tree-sitter-python`, `-javascript`, `-typescript`, `-java`, `-go`, `-c`, `-cpp`, `-rust`).
  Decision: `tree-sitter-language-pack` ≥1.x downloads grammars from GitHub at runtime —
  unacceptable for a zero-setup offline app (and blocked in the build sandbox). The official
  per-language wheels bundle compiled grammars, have macOS/Linux/Windows wheels, and pin cleanly.
  A regex-based fallback parser covers unrecognized languages (file appears with a structural
  summary) and survives even if a grammar wheel fails to install.
- Index store: SQLite (stdlib) per repo under `data/index/`. JSON was rejected: a 300k-line repo
  produces ~100k units; SQLite gives lazy queries, incremental commits, and no extra deps.
- Ingestion: `git clone --depth 1` via git CLI (no GitPython dep) or local directory path.
  Skip lists for vendored/build dirs, >1 MB files, binary sniff (NUL in first 8 KB),
  minified-JS heuristic (avg line length > 300).

**Hierarchy (semantic-zoom levels)**
- L4 system → L3 modules (every code-bearing directory; single-child chains collapsed at top) →
  L2 files & classes → L1 functions/methods → L0 statement blocks (split on blank lines /
  compound statements, capped per function).
- Explanations are generated bottom-up: module context = child file summaries, etc.
- Cross-links: `[[unit_id|label]]` markdown extension resolved by the API, rendered as
  navigating links in the UI.

**Relationship graph** — imports (resolved within repo; unresolved → external), calls
(heuristic symbol resolution: same class → same file → imports → unique global), inheritance,
containment. Edges stored at the finest level; aggregated to whatever nodes are visible on the
canvas at query time (parent-chain mapping, memoized).

**LLM layer** — `Explainer.explain(unit, context, level) -> Explanation` with four backends:
anthropic, openai-compatible (any base_url), ollama, structural (offline AST-based, always
available). Disk cache keyed `sha256(prompt_version | level | code)` — exactly as specced, so
unchanged code is never re-explained. Structural results are cached but marked, and a live
backend will transparently regenerate over them. **The bundled sample repo ships with a fully
populated cache written by me (the model) during this build — same cache format, same read
path as live backends, so adding a key later changes nothing in code.**

**Frontend** — React 18 + TypeScript + Vite. Custom SVG canvas with `d3-zoom` for pan/zoom and
true semantic zoom (expansion reveals children inside container nodes; not pixel scaling);
`dagre` for layered layout; `highlight.js` for syntax highlighting; `marked` for explanation
markdown. Plain CSS design tokens instead of Tailwind (one less build dep; full control of the
dark IDE aesthetic). **The built `frontend/dist` is committed**, so the end user needs only
Python — `npm` is required solely for frontend development.

Substitutions vs. the suggested stack, with reasons:
- Shiki/Monaco → highlight.js: Monaco is ~5 MB and overkill for read-only viewing; Shiki's WASM
  + grammar payload is heavy. highlight.js gives proper multi-language highlighting at ~120 kB.
- Cytoscape/React Flow → d3-zoom + dagre + custom SVG: semantic zoom with in-place container
  expansion needs custom node rendering anyway; owning the render loop gives smoother
  level-reveal transitions than fighting a general-purpose graph lib.
- Tailwind → CSS custom properties: fewer moving parts, same aesthetic control.

**Run experience** — `./run.sh` (or `make run`): creates `.venv`, installs pinned Python deps,
starts uvicorn serving both API and the pre-built frontend, opens the browser. The bundled
sample repo (`sample_repo/orbit`) is indexed on first launch in seconds; its explanation cache
ships in `data/cache/`. Zero keys, zero config.

**Sample repos** — two built in:
1. `orbit` — a purpose-built ~1k-line task-tracker (Python server + JS web client + CLI) so
   that *every* unit can carry a genuinely hand-written explanation.
2. CodeAtlas's own backend source (dogfooding), explained via the structural backend + curated
   entries for the important units.

## Phase checklist
- [x] 1. Scaffold & plan
- [x] 2. Ingestion + parsing (tree-sitter, 8 languages + fallback)
- [x] 3. Relationship graph + L0–L4 hierarchy
- [x] 4. Explainer: 4 backends + disk cache
- [x] 5. Sample repo + hand-written explanation cache
- [x] 6. API
- [x] 7. GUI shell (dark theme, panels, tree, search, breadcrumb)
- [x] 8. Semantic-zoom canvas
- [x] 9. Explanations + cross-linking in UI
- [x] 10. End-to-end integration
- [x] 11. Scale test (large OSS repo)
- [x] 12. Docs + clean-state verification

## Decisions & assumptions (running)
- 2026-07-01 — Sandbox check: Python 3.10.12, Node 22, git OK, pypi/npm reachable,
  GitHub cloning allowed. tree-sitter 0.26 + per-language wheels verified working.
- Assumption: user machine has Python ≥3.10 and git on PATH. run.sh checks both and says so
  plainly if missing.
- L0 blocks are only materialized for functions 8–400 lines; beyond/below that the
  function-level explanation stands alone (keeps unit counts sane on generated/huge files).
- SQLite journal handling: WAL is probed with a real write at indexing time and falls back
  to DELETE journal on filesystems that reject WAL (network mounts, some virtual FS).
  Reader connections set only `busy_timeout` — running journal pragmas on every per-thread
  connection caused "database is locked" under concurrent API load (found via browser
  stress test; fixed).
- Zoom/camera: hand-rolled pan/zoom + rAF-eased camera instead of d3-zoom — full control
  over semantic-zoom thresholds (auto-expand when a node's apparent width > 480 px,
  auto-collapse < 180 px, hysteresis in between, hard cap ~700 visible nodes) with zero
  extra dependencies.
- Layout: custom nested "dependency columns" (longest-path layering per container, cycles
  tolerated by capped relaxation; isolated nodes balanced across columns). Containers grow
  to fit laid-out children, so expansion is true reveal-in-place.
- Edge model: finest-level edges in SQLite; the API aggregates them to the currently
  visible node set (parent-chain climb, memoized; edge list cached per repo handle). The
  canvas sends its set of *collapsed visible* nodes — expanded containers are transparent.
- Per-container child cap of 60 (largest by loc, "+N more" in the header) keeps huge
  directories legible; everything remains reachable via tree + search.
- Call resolution ladder: same class → same file → imported files → unique global, with a
  noise list of ultra-common names. Precision over recall by design.
- Explanation cache is content-keyed (`sha256(prompt_version|level|code-hash)`); container
  units hash the sorted child hashes, so keys are machine-portable. That's why the sample's
  curated cache ships in `data/cache/` while indexes (`data/index/`, absolute paths inside)
  are rebuilt per machine on first launch (~1 s for the sample).
- "Fable is its own LLM": 212 curated explanations — every unit of the sample repo,
  L4 → L0 — written by the model at build time, seeded through
  `scripts/seed_sample_cache.py` (resolves `[[q:qname|label]]` → real unit ids; 0 dangling
  links at seed time), stored as `generated_by="curated"`, `model="claude-fable-5"`.
  Same read path as live backends, verified by the API smoke test.
- The live-LLM path was verified without credentials: `scripts/verify_llm_backends.py`
  runs a local mock speaking all three protocols (OpenAI chat-completions, Anthropic
  messages, Ollama chat) and asserts generate → disk-cache → serve for each, then re-seeds
  the curated entry it overwrote.
- httpx proxy resilience: if proxy env vars demand a scheme httpx can't load (SOCKS
  without socksio), the client retries with `trust_env=False` instead of failing.
- The stale-asset problem: hashed bundle filenames accumulate in `frontend/dist/assets`
  across rebuilds; solved during the build with rsync --delete.

## Verification performed (all automated, actually run)
- `scripts/api_smoke.py` — every endpoint against the sample and against flask; includes
  cross-link integrity (link ids resolve to real units).
- Browser walkthroughs with headless Chromium (Playwright): first paint of the L4 map;
  click-select → breadcrumb/explanation; double-click expansion; file → curated write-up
  with 8 cross-links; cross-link click → navigates + re-centers + expands ancestors;
  search → L1 function → click block line → L0 explanation with block highlight;
  repo switching; two simultaneous expansions; zero console errors after fixes.
- Scale: Django @ ~596k loc / 3,592 files → indexed in 5.3 s, 86,642 units, 86,419 edges,
  0 parse errors, 60 MB index. API latencies at that scale: graph root 115 ms (first call,
  builds caches), drill 25 ms, edge aggregation 33 ms, search 12 ms, cached explanation
  1 ms. UI walkthrough on Django (search QuerySet → L2 class of 2,038 lines) smooth,
  no console errors.
- Git-URL ingestion end-to-end via the API (pallets/click): clone → progress → ready →
  graph/search work.
- Frontend builds clean (`tsc --noEmit` + vite, 0 warnings that matter; bundle 318 kB /
  103 kB gzip).

## Known limitations / next steps
- Call resolution is heuristic (no type inference): dynamic dispatch, decorators that
  rewrap, monkey-patching and reflection are invisible or ambiguous; ambiguous global
  names are dropped rather than guessed. Next step: optional per-language resolvers
  (e.g. jedi/pyright for Python) behind the same edge model.
- Bottom-up generation is lazy, not eager: a container's context uses child summaries that
  exist at request time (cached or structural facts). An eager "explain everything
  bottom-up" batch mode with cost estimation would be the next feature for live backends.
- The regex fallback for Ruby/PHP/C#/… detects symbols but not calls/imports, so those
  files participate in the tree and search but only weakly in the graph.
- Two *processes* writing one board data-file can race (documented in the sample's own
  explanations, ironically); similarly two CodeAtlas instances indexing the same repo id
  would collide. Single-instance assumption.
- Curated cache invalidates per-unit if sample source is edited (content-keyed): edited
  units silently fall back to structural until re-seeded — run `make seed` after touching
  `sample_repo/`.
- Canvas renders ~700 nodes comfortably; beyond that auto-expansion stops. WebGL or
  canvas2d tiling would be the way to lift the ceiling.
- `frontend/dist` ships in-repo for the zero-Node run experience; remember to rebuild it
  when changing frontend source.
- Windows: run.sh is POSIX; README documents the manual equivalent. A run.bat would be a
  nice addition.

## Phase checklist — final
All 12 phases complete (see top of file). Definition-of-done items verified on 2026-07-02:
one-command run ✓, five navigable levels with semantic zoom + cross-links ✓, dark cohesive
GUI with real syntax highlighting ✓, four LLM backends + working disk cache with live-path
verification ✓, large-repo performance (Django, ~596k loc) ✓, README + BUILD_LOG ✓,
screenshots in docs/screenshots ✓.
