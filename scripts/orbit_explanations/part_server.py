# Curated explanations: server/* files and shared/config.py internals.
# Written by Claude Fable 5 at build time. Syntax: [[q:<qname>|label]].
# flake8: noqa: E501

EXPLANATIONS: dict[str, str] = {

# ============================================================ shared/config.py internals
"shared/config.py::Config": """**Frozen dataclass holding one process's settings** — host, port, data file, auth secret, auth toggle. `frozen=True` means neither the server nor the CLI can mutate config after [[q:shared/config.py::load_config|load_config]] builds it; any "just tweak it at runtime" temptation is a compile-away. Passed whole into [[q:server/app.py::serve|serve]] and read field-by-field there.""",

"shared/config.py::_read_config_file": """**Reads `orbit.json` and returns its dict — or `{}` on any problem.** Missing file, permission error, malformed JSON: all collapse to "no file-level overrides" rather than a crash, because a broken optional config file shouldn't take down startup. The trade-off: a typo'd `orbit.json` is silently ignored. Middle layer of [[q:shared/config.py::load_config|load_config]]'s precedence chain.""",

"shared/config.py::_env_overrides": """**Collects `ORBIT_*` environment variables into an overrides dict**, coercing each value to the type of its default: bools accept `1/true/yes/on`, ints go through `int()`, strings pass through. Only keys present in `DEFAULTS` are looked up at all — the environment can't invent new settings, and `int('abc')` raising loudly on garbage is deliberate (env typos *should* fail fast, unlike the forgiving [[q:shared/config.py::_read_config_file|file reader]]). Top layer of the precedence chain.""",

"shared/config.py::_env_overrides#b1": """Setup: an empty result dict, then the loop header iterating `DEFAULTS` — the defaults dict doubles as the schema of known setting names.""",

"shared/config.py::_env_overrides#b2": """Per-key work: read `ORBIT_<KEY>`; skip if unset; otherwise coerce by the *default's* type — bool names accept `1/true/yes/on`, int names go through `int()`, everything else stays a string. This is why `DEFAULTS` is the single source of truth for both names and types.""",

"shared/config.py::_env_overrides#b3": """Returns the accumulated overrides — an empty dict when no `ORBIT_*` vars are set, which merges as a no-op in [[q:shared/config.py::load_config|load_config]].""",

"shared/config.py::load_config": """**The three-layer merge: defaults ← `orbit.json` ← environment.** Later layers win, so ops can override a checked-in config file with one env var. The final `known = {k: merged[k] for k in DEFAULTS}` filter drops unknown keys before constructing [[q:shared/config.py::Config|Config]] — protecting the frozen dataclass from `TypeError` on unexpected fields. Called at startup by both [[q:server/app.py::serve|serve]] and [[q:cli/orbit_cli.py::main|main]]; that shared call is what keeps both surfaces pointed at the same board file.""",

# ============================================================ server/models.py
"server/models.py": """### `models.py` — the domain, and nothing but the domain

Defines what Orbit's data *is* and what it may *do*: the [[q:server/models.py::Task|Task]] and [[q:server/models.py::Project|Project]] dataclasses, their validation, and the status state machine (`ALLOWED_TRANSITIONS`) enforced by [[q:server/models.py::Task.transition|Task.transition]].

The file has zero imports from the rest of Orbit — no storage, no HTTP — which is the point: rules here are enforced identically whether a change arrives via the [[q:server/app.py|HTTP API]] or the [[q:cli/orbit_cli.py|CLI]], and they're testable with nothing but the interpreter. The exception hierarchy is small and intentional: [[q:server/models.py::InvalidTransition|InvalidTransition]] *is a* [[q:server/models.py::ValidationError|ValidationError]] *is a* `ValueError`, so callers can catch at whichever granularity they need — [[q:server/app.py::OrbitHandler._handle|the HTTP layer]] maps the two classes to different status codes (409 vs 400).""",

"server/models.py::ValidationError": """**Base exception for "user input broke a model rule"** — empty titles, unknown statuses, bad colors. Subclasses `ValueError`, so even code that's never heard of Orbit handles it sanely. The HTTP layer maps it to **400 Bad Request** in [[q:server/app.py::OrbitHandler._handle|_handle]]; the CLI prints it to stderr. Parent of [[q:server/models.py::InvalidTransition|InvalidTransition]].""",

"server/models.py::InvalidTransition": """**Raised when a task is asked to move along an arrow the state machine doesn't have** — e.g. `archived → doing`. Distinct from its parent [[q:server/models.py::ValidationError|ValidationError]] so the HTTP layer can answer **409 Conflict** ("legal request, wrong current state") instead of 400 ("malformed request"). Raised only by [[q:server/models.py::Task.transition|Task.transition]].""",

"server/models.py::new_id": """**Generates a 12-hex-char id** by truncating `uuid4`. Short enough to type in the CLI (and to prefix-match in [[q:cli/orbit_cli.py::cmd_done|cmd_done]]), random enough for a single-user board — 48 bits gives ~50% collision odds only around 16 million tasks. A real multi-tenant system would keep the full UUID; the truncation is a usability trade, not an oversight.""",

"server/models.py::validate_title": """**Normalizes and validates a task title, returning the cleaned value.** `" ".join(title.split())` collapses runs of whitespace (tabs, newlines, doubles) into single spaces and trims the ends — so `"  fix   bug "` becomes `"fix bug"`. Empty-after-cleaning and >200 chars raise [[q:server/models.py::ValidationError|ValidationError]]. Called from [[q:server/models.py::Task.__post_init__|Task.__post_init__]], meaning there is no code path that constructs a Task with a dirty title.""",

"server/models.py::validate_title#b1": """The normalize step: `split()` with no arguments splits on *any* whitespace run, so the rejoin collapses tabs/newlines/multiple spaces to single spaces and strips both ends — one idiom, three cleanups.""",

"server/models.py::validate_title#b2": """Rejects titles that are empty *after* cleaning — catching `""`, `"   "`, and `"\\t\\n"` alike with one check on the normalized value.""",

"server/models.py::validate_title#b3": """The length cap (200 chars), applied after normalization so padding whitespace can't dodge it. Keeps CLI tables and web rows renderable.""",

"server/models.py::validate_title#b4": """Returns the *cleaned* title — callers must use the return value, not the argument; [[q:server/models.py::Task.__post_init__|Task.__post_init__]] does exactly that by reassigning `self.title`.""",

"server/models.py::Task": """**The central domain object: one unit of work moving across the board.**

Fields tell the story: `title` (validated), `status` (one of `todo/doing/done/archived`), `priority`, optional `project_id`, free-form `tags`, and paired timestamps. Everything except `title` has a default, so `Task(title="x")` is a fully valid new task — defaults *are* the creation policy.

Behavior is deliberately thin: [[q:server/models.py::Task.transition|transition]] is the only interesting method, enforcing `ALLOWED_TRANSITIONS`; [[q:server/models.py::Task.touch|touch]] maintains `updated_at`; [[q:server/models.py::Task.to_dict|to_dict]]/[[q:server/models.py::Task.from_dict|from_dict]] are the JSON boundary. Validation runs in [[q:server/models.py::Task.__post_init__|__post_init__]], so both construction paths — fresh from user input, or rehydrated from disk by [[q:server/storage.py::JsonStore.load|JsonStore.load]] — pass the same checks. A hand-edited data file with a bogus status fails at load, not at some later mutation.""",

"server/models.py::Task.__post_init__": """**The dataclass validation hook — runs on every construction, no exceptions.** Reassigns `self.title` through [[q:server/models.py::validate_title|validate_title]] (normalization is a side effect of validation), then membership-checks `status` and `priority` against the module-level tuples. Because [[q:server/models.py::Task.from_dict|from_dict]] also constructs via `cls(**known)`, data loaded from disk is re-validated on every startup — corrupt files fail fast and loudly.""",

"server/models.py::Task.transition": """**The state machine's enforcement point — the most important dozen lines in the sample.**

Looks up the current status's allowed destinations in `ALLOWED_TRANSITIONS` and either mutates (`status`, then [[q:server/models.py::Task.touch|touch]]) or raises [[q:server/models.py::InvalidTransition|InvalidTransition]] with a message that names *both* the illegal arrow and the legal ones — an error you can act on. Unknown statuses raise plain [[q:server/models.py::ValidationError|ValidationError]] first (bad input ≠ bad state). Returns `self` for chaining.

Every consumer funnels through here: [[q:server/app.py::build_router.update_status|update_status]] over HTTP (409 on failure), [[q:cli/orbit_cli.py::cmd_done|cmd_done]] from the CLI, and the web client's Finish/Archive buttons via [[q:web/app.js::OrbitApp.advance|advance]]. One rule, one place, three surfaces.""",

"server/models.py::Task.transition#b1": """Validates the *destination* exists at all — moving to `"bananas"` is a [[q:server/models.py::ValidationError|ValidationError]] (bad input), reserving [[q:server/models.py::InvalidTransition|InvalidTransition]] for real statuses reached via an illegal arrow.""",

"server/models.py::Task.transition#b2": """Fetches the legal destination set for the task's *current* status from `ALLOWED_TRANSITIONS` — the dict-of-sets encoding of the state diagram.""",

"server/models.py::Task.transition#b3": """The gate: destination not in the allowed set → raise. Note `archived` maps to an empty set, making it terminal; the error message says so explicitly.""",

"server/models.py::Task.transition#b4": """The error construction: names the current state, the refused destination, and the sorted list of legal moves — designed to be shown verbatim to users (the web client surfaces it from the 409 body).""",

"server/models.py::Task.transition#b5": """The mutation, reached only after both checks: set the new status, [[q:server/models.py::Task.touch|touch]] the timestamp, return `self` so callers can chain (`task.transition("done").to_dict()`).""",

"server/models.py::Task.touch": """**Bumps `updated_at` to now.** Trivial by design — the discipline is that every mutation path calls it (see [[q:server/models.py::Task.transition|transition]]), keeping "when did this last change" trustworthy without an ORM's dirty-tracking.""",

"server/models.py::Task.to_dict": """**Task → plain dict via `dataclasses.asdict`** — the serialization half of the JSON boundary. Used by [[q:server/storage.py::JsonStore.save|JsonStore.save]] for the data file and by every HTTP handler in [[q:server/app.py::build_router|build_router]] for response bodies; the two representations are identical by construction.""",

"server/models.py::Task.from_dict": """**Dict → Task, ignoring unknown keys.** Filters the input against `cls.__dataclass_fields__` before calling the constructor, so a data file written by a *newer* Orbit (with extra fields) still loads in an older one — cheap forward compatibility. Crucially, construction runs [[q:server/models.py::Task.__post_init__|__post_init__]], so deserialized data is validated exactly like fresh input. Used by [[q:server/storage.py::JsonStore.load|JsonStore.load]] and the POST handler in [[q:server/app.py::build_router.create_task|create_task]].""",

"server/models.py::Project": """**A named bucket for grouping tasks** — `name`, generated `id`, display `color`. Validation in [[q:server/models.py::Project.__post_init__|__post_init__]] mirrors Task's: normalized non-empty name, color must look like `#rgb`/`#rrggbb`. Tasks reference projects loosely by `project_id` with no referential integrity — deleting a project orphans its tasks' pointers, a documented simplification of the sample. Persisted by [[q:server/storage.py::JsonStore|JsonStore]], listed via [[q:server/app.py::build_router.list_projects|list_projects]].""",

"server/models.py::Project.__post_init__": """**Validates a project on construction**: whitespace-normalizes the name (same idiom as [[q:server/models.py::validate_title|validate_title]]) and rejects empties; then a shape check on `color` — leading `#`, length 4 or 7. It doesn't verify hex digits, a deliberate looseness: the color only ever reaches CSS, where a bad value degrades harmlessly.""",

"server/models.py::Project.to_dict": """**Project → dict for JSON**, mirroring [[q:server/models.py::Task.to_dict|Task.to_dict]]. Consumed by [[q:server/storage.py::JsonStore.save|save]] and the projects endpoint.""",

"server/models.py::Project.from_dict": """**Dict → Project with unknown-key filtering**, mirroring [[q:server/models.py::Task.from_dict|Task.from_dict]] — same forward-compatibility trick, same re-validation on load.""",

# ============================================================ server/storage.py
"server/storage.py": """### `storage.py` — the only file that touches the disk

One class, [[q:server/storage.py::JsonStore|JsonStore]], owning one JSON file: full board in memory, atomic write-back on every mutation. Both the [[q:server/app.py|HTTP server]] and the [[q:cli/orbit_cli.py|CLI]] construct a JsonStore over the same path (from [[q:shared/config.py::load_config|shared config]]), which is the mechanism that keeps two independent processes consistent — the file is the database.

The two ideas worth stealing: **atomic saves** in [[q:server/storage.py::JsonStore.save|save]] (write a temp file, `os.replace` over the target — a crash can lose the newest write but can never corrupt the file), and **validate-on-load** in [[q:server/storage.py::JsonStore.load|load]] (rehydrating through [[q:server/models.py::Task.from_dict|Task.from_dict]] re-runs model validation, so hand-edited garbage fails at startup with a clear [[q:server/storage.py::StorageError|StorageError]], not deep inside a request). An `RLock` serializes mutations from the threaded HTTP server.""",

"server/storage.py::StorageError": """**"The data file exists but can't be used"** — unreadable or unparseable JSON, wrapped with the path and underlying cause. Distinct from validation errors: this is an operational problem (disk, corruption), so [[q:server/app.py::OrbitHandler._handle|the HTTP layer]] maps it to **500**, not 4xx. Raised only in [[q:server/storage.py::JsonStore.load|load]].""",

"server/storage.py::JsonStore": """**The persistence layer: whole board in RAM, one JSON file on disk.**

Reads go through lazy [[q:server/storage.py::JsonStore.load|load]] (first access parses the file; subsequent calls no-op via the `_loaded` flag). Every mutation — [[q:server/storage.py::JsonStore.upsert_task|upsert_task]], [[q:server/storage.py::JsonStore.delete_task|delete_task]], [[q:server/storage.py::JsonStore.upsert_project|upsert_project]] — takes the `RLock`, applies the change to the in-memory dicts, and immediately calls atomic [[q:server/storage.py::JsonStore.save|save]]. Write-through, not write-behind: durability over throughput, the right trade at this scale.

Query helpers ([[q:server/storage.py::JsonStore.list_tasks|list_tasks]] with its urgent-first ordering, [[q:server/storage.py::JsonStore.stats|stats]] for the dashboard) keep presentation-ordering decisions in one place, shared by CLI and web. Known limit, worth knowing: two *processes* can interleave load/save and lose an update — the lock only serializes threads within one process.""",

"server/storage.py::JsonStore.__init__": """**Cheap constructor: no I/O.** Stores the path, creates the `RLock`, initializes empty dicts and the `_loaded=False` flag. The file isn't read until the first query triggers [[q:server/storage.py::JsonStore.load|load]] — so merely importing/constructing a store never fails, only using one can.""",

"server/storage.py::JsonStore.load": """**Lazy, idempotent read of the data file into memory.** Guarded by `_loaded` so it runs once; every public method calls it first, making the store self-initializing. Rehydrates rows through [[q:server/models.py::Task.from_dict|Task.from_dict]] / [[q:server/models.py::Project.from_dict|Project.from_dict]] — which means model validation re-runs on load, and a hand-edited file with an illegal status fails *here*, wrapped as [[q:server/storage.py::StorageError|StorageError]] with the path in the message. A missing file is not an error: it's an empty board.""",

"server/storage.py::JsonStore.load#b1": """The idempotence gate: `_loaded` short-circuits repeat calls, so sprinkling `self.load()` at the top of every query costs one attribute check.""",

"server/storage.py::JsonStore.load#b2": """The real work: if the file exists, parse JSON (OSError/JSONDecodeError → [[q:server/storage.py::StorageError|StorageError]] with cause chained via `from e`), then rebuild both dicts keyed by id through the models' validating `from_dict`. Sets `_loaded` regardless — an absent file yields a valid empty board.""",

"server/storage.py::JsonStore.save": """**The atomic write — the file-integrity core of the sample.**

Serializes both dicts to a temp file *in the same directory* (same filesystem — required for an atomic rename), then `os.replace(tmp, path)`, which the OS guarantees is all-or-nothing on POSIX and Windows. A crash before the replace leaves the old file intact; after, the new one — never a half-written hybrid. The `finally` cleans up the temp file on failure, and `mkdir(parents=True)` makes first-run "just work". Called by every mutator while holding the lock.""",

"server/storage.py::JsonStore.save#b1": """Builds the serializable payload: both dicts flattened to lists via the models' `to_dict`. Shape matches what [[q:server/storage.py::JsonStore.load|load]] expects — the round-trip contract lives in these two methods.""",

"server/storage.py::JsonStore.save#b2": """The atomic dance: `mkstemp` in the target's own directory (cross-filesystem renames aren't atomic), write + implicit flush via the context manager, `os.replace` to swap it in, and a `finally` that unlinks the temp file if anything failed before the swap.""",

"server/storage.py::JsonStore.list_tasks": """**The one query every surface uses** — optional status/project filters, then the board's canonical ordering: priority rank (urgent → low), ties broken newest-first. The rank dict maps unknown priorities to 9 (sorted last, never crashing). CLI table and web board both display in exactly this order because both call this method — ordering is a *storage* decision here, made once.""",

"server/storage.py::JsonStore.list_tasks#b1": """Ensure loaded, snapshot the values into a fresh list — callers get a copy they can filter without mutating store state.""",

"server/storage.py::JsonStore.list_tasks#b2": """Status filter, applied only when requested — `None` means "all", so the CLI's bare `orbit list` and the web's unfiltered board share this path.""",

"server/storage.py::JsonStore.list_tasks#b3": """Project filter, same optional pattern — combining both filters is just two sequential list comprehensions.""",

"server/storage.py::JsonStore.list_tasks#b4": """The ordering: sort key is `(priority_rank, -created_at)` — urgent first, then newest first within a rank. `rank.get(p, 9)` future-proofs against priorities this version doesn't know.""",

"server/storage.py::JsonStore.get_task": """**Id → [[q:server/models.py::Task|Task]] or `None`.** A dict lookup after ensuring [[q:server/storage.py::JsonStore.load|load]] — `None` (not an exception) for misses, letting callers choose their own failure mode: 404 in [[q:server/app.py::build_router.get_task|the HTTP handler]], prefix-search fallback in [[q:cli/orbit_cli.py::cmd_done|cmd_done]].""",

"server/storage.py::JsonStore.upsert_task": """**Insert-or-replace a task, then persist immediately.** Lock → load → dict assignment (keyed by `task.id`, so create and update are the same operation) → atomic [[q:server/storage.py::JsonStore.save|save]]. Write-through means a power cut after this returns loses nothing. Callers: [[q:server/app.py::build_router.create_task|create_task]], [[q:server/app.py::build_router.update_status|update_status]], [[q:cli/orbit_cli.py::cmd_add|cmd_add]], [[q:cli/orbit_cli.py::cmd_done|cmd_done]].""",

"server/storage.py::JsonStore.delete_task": """**Remove by id; report whether anything was removed.** `dict.pop(id, None)` gives existence and removal in one step; saving only when something changed avoids pointless disk writes. The boolean return becomes 404-vs-200 in [[q:server/app.py::build_router.delete_task|the HTTP handler]] and exit-code-vs-message in [[q:cli/orbit_cli.py::cmd_rm|cmd_rm]].""",

"server/storage.py::JsonStore.delete_task#b1": """Take the lock — deletion is a compound load-mutate-save sequence that must not interleave with other writers.""",

"server/storage.py::JsonStore.delete_task#b2": """`pop(id, None)` and compare: one operation determines both "did it exist" and "it's gone now". Save only if it existed.""",

"server/storage.py::JsonStore.delete_task#b3": """Return the existence flag — the caller decides whether a miss is an error (HTTP 404) or just information.""",

"server/storage.py::JsonStore.list_projects": """**All projects, alphabetically by case-folded name** — presentation ordering decided in storage, same philosophy as [[q:server/storage.py::JsonStore.list_tasks|list_tasks]]. Serves [[q:server/app.py::build_router.list_projects|the projects endpoint]].""",

"server/storage.py::JsonStore.upsert_project": """**Insert-or-replace a project and persist** — structurally identical to [[q:server/storage.py::JsonStore.upsert_task|upsert_task]], operating on the projects dict.""",

"server/storage.py::JsonStore.stats": """**Board-level aggregates for the web dashboard header**: total tasks, per-status counts (all four statuses always present, zeros included), project count. Pre-seeding the status dict means the client never needs missing-key handling — shape stability as an API courtesy. Served by [[q:server/app.py::build_router.board_stats|board_stats]] and rendered by [[q:web/views.js::renderStats|renderStats]].""",

"server/storage.py::JsonStore.stats#b1": """Load, then pre-seed the counter dict with all four statuses at zero — the response shape is fixed regardless of board contents.""",

"server/storage.py::JsonStore.stats#b2": """Tally loop: one pass over tasks incrementing the status buckets. The `.get(…, 0)` fallback tolerates statuses outside the seeded four (belt-and-braces with validate-on-load).""",

"server/storage.py::JsonStore.stats#b3": """Assemble the payload: total, the by-status dict, and the project count — exactly what [[q:web/views.js::renderStats|renderStats]] destructures on the other side of the wire.""",

# ============================================================ server/router.py
"server/router.py": """### `router.py` — URL dispatch in eighty dependency-free lines

The answer to "which code handles `POST /api/tasks/abc123/status`?". Three pieces: [[q:server/router.py::compile_path|compile_path]] turns `{id}`-style patterns into regexes with named groups; [[q:server/router.py::Route|Route]] is one (method, pattern, handler) binding; [[q:server/router.py::Router|Router]] is the ordered table with first-match-wins [[q:server/router.py::Router.dispatch|dispatch]].

Two design choices worth noticing. Dispatch returns `(None, {})` on a miss instead of raising — a routing miss is a normal outcome (404), not an exceptional one, so the caller ([[q:server/app.py::OrbitHandler._handle|_handle]]) stays exception-free on the hot path. And [[q:server/router.py::Router.allowed_methods|allowed_methods]] exists purely to answer *"wrong method or wrong path?"* — the difference between a proper 405-with-Allow-header and a 404, a courtesy many hand-rolled routers skip.""",

"server/router.py::compile_path": """**Pattern → compiled regex**: swaps every `{name}` for the named group `(?P<name>[^/]+)`, anchors with `^…$`, compiles once at registration. `[^/]+` (not `.+`) is the load-bearing detail — a placeholder matches exactly one path segment, so `/api/tasks/{id}` cannot swallow `/api/tasks/abc/status`. Match results surface as `groupdict()` params in [[q:server/router.py::Route.match|Route.match]].""",

"server/router.py::Route": """**One row of the routing table**: HTTP method, original path (kept for debugging), compiled pattern, handler callable. A frozen-in-spirit dataclass whose only behavior is [[q:server/router.py::Route.match|match]]. Constructed exclusively by [[q:server/router.py::Router.add|Router.add]].""",

"server/router.py::Route.match": """**Does this route match this request?** Method check first (cheap string compare), then the regex; returns `groupdict()` — e.g. `{"id": "abc123"}` — on a hit, `None` on a miss. The subtle contract: an empty dict is a *successful* match of a pattern with no placeholders, which is why callers must test `is not None` rather than truthiness — a bug-in-waiting this codebase gets right in [[q:server/router.py::Router.dispatch|dispatch]].""",

"server/router.py::Router": """**The ordered route table.** [[q:server/router.py::Router.add|add]] appends; [[q:server/router.py::Router.dispatch|dispatch]] scans linearly, first match wins — registration order is precedence, which keeps behavior perfectly predictable (no specificity scoring to reason about). Linear scan over seven routes is nothing; it'd be the thing to fix somewhere around a few hundred. Populated once by [[q:server/app.py::build_router|build_router]], consulted on every request by [[q:server/app.py::OrbitHandler._handle|_handle]].""",

"server/router.py::Router.__init__": """Just the empty `_routes` list. Underscore-private: the table's only mutation path is [[q:server/router.py::Router.add|add]], its only readers [[q:server/router.py::Router.dispatch|dispatch]] and [[q:server/router.py::Router.allowed_methods|allowed_methods]].""",

"server/router.py::Router.add": """**Registers a binding**: uppercases the method, compiles the pattern via [[q:server/router.py::compile_path|compile_path]] (once, at startup — never per request), wraps everything in a [[q:server/router.py::Route|Route]], appends. Order of `add` calls in [[q:server/app.py::build_router|build_router]] is match precedence.""",

"server/router.py::Router.dispatch": """**The lookup at the heart of every request**: scan routes in order, return `(handler, params)` at the first hit, `(None, {})` if nothing matches.

The miss-value design is the interesting part — no exception, because a miss is normal control flow that [[q:server/app.py::OrbitHandler._handle|the caller]] turns into 404 (or, after consulting [[q:server/router.py::Router.allowed_methods|allowed_methods]], 405). Note the `is not None` test against [[q:server/router.py::Route.match|match]]'s return: an empty params dict from a placeholder-less route like `GET /api/stats` is still a successful match.""",

"server/router.py::Router.dispatch#b1": """The scan loop: ask each [[q:server/router.py::Route.match|Route.match]] in registration order; the `is not None` comparison (not truthiness!) correctly treats an empty groupdict as a hit.""",

"server/router.py::Router.dispatch#b2": """First hit returns immediately with the bound handler and extracted params — first-match-wins is what makes route precedence equal registration order.""",

"server/router.py::Router.dispatch#b3": """The miss value `(None, {})`: tuple-shaped like a hit, so the caller unpacks unconditionally and checks the handler for `None` — no try/except in the dispatch path.""",

"server/router.py::Router.allowed_methods": """**Which methods *would* match this path?** Ignores method, collects `route.method` for every pattern hit, returns them sorted. Exists for one reason: letting [[q:server/app.py::OrbitHandler._handle|_handle]] distinguish "no such resource" (404) from "resource exists, wrong verb" (405 + `allowed` list in the body) — correct HTTP semantics from a toy router.""",

# ============================================================ server/auth.py
"server/auth.py": """### `auth.py` — stateless HMAC bearer tokens

Session-table-free auth: a token is `user:issued_at:signature` where the signature is HMAC-SHA256 over the first two parts with a server secret. Verification = recompute and compare; possession of a valid signature proves the server issued it. The whole scheme is [[q:server/auth.py::TokenAuth|one class]] plus [[q:server/auth.py::AuthError|one exception]].

Real crypto hygiene despite the size: constant-time comparison (`hmac.compare_digest`) against timing attacks, and a TTL check so leaked tokens age out. Real limitations too, worth knowing when you graduate from the sample: no revocation (can't invalidate one token without rotating the secret for all), and the payload is *authenticated but not encrypted* (anyone can read the username; nobody can forge it). Enforced per-request in [[q:server/app.py::OrbitHandler._check_auth|_check_auth]], though the sample config ships with auth disabled.""",

"server/auth.py::AuthError": """**One exception for every way a token can be bad** — missing, malformed, forged, expired. Subclasses `PermissionError` (the closest stdlib semantic). Deliberately coarse: [[q:server/app.py::OrbitHandler._handle|the HTTP layer]] maps any AuthError to a single **401** so responses don't leak *which* check failed — "bad signature" vs "expired" is useful information to an attacker probing tokens.""",

"server/auth.py::TokenAuth": """**Issues and verifies HMAC-signed bearer tokens.** Constructed once in [[q:server/app.py::serve|serve]] with the configured secret; [[q:server/auth.py::TokenAuth.issue|issue]] mints `user:timestamp:signature`, [[q:server/auth.py::TokenAuth.verify|verify]] recomputes and checks. Stateless by design — nothing stored per token, so verification scales and survives restarts, at the price of no per-token revocation. The `__init__` refuses secrets under 8 chars: short secrets make the HMAC brute-forceable, so it fails at construction rather than quietly running insecure.""",

"server/auth.py::TokenAuth.__init__": """**Validates the secret, stores it as bytes.** The ≥8-char check is a guardrail against `secret="x"` in production; encoding once here keeps [[q:server/auth.py::TokenAuth._sign|_sign]] clean. Raising `ValueError` at construction means a misconfigured server dies at startup, not at first login.""",

"server/auth.py::TokenAuth._sign": """**The signing primitive**: HMAC-SHA256 over the payload with the server key, hex-encoded. Both [[q:server/auth.py::TokenAuth.issue|issue]] and [[q:server/auth.py::TokenAuth.verify|verify]] call this same function — signing and verification can't drift apart because they're literally the same code.""",

"server/auth.py::TokenAuth.issue": """**Mints a token for a user**: payload `user:unix_now`, then `payload:signature`. The one validation — no `:` in usernames — protects the token's own delimiter format from injection (a user named `alice:0` could otherwise shift the timestamp field). Timestamp in the clear is fine: it's signed, so tampering with it invalidates the token.""",

"server/auth.py::TokenAuth.verify": """**The gatekeeper: token in, username out, or [[q:server/auth.py::AuthError|AuthError]].**

Checks run cheapest-first: shape (exactly 3 `:`-parts), then signature — recomputed via [[q:server/auth.py::TokenAuth._sign|_sign]] and compared with **`hmac.compare_digest`**, the constant-time comparison that prevents attackers from forging signatures byte-by-byte via response timing — then timestamp parseability, then TTL (one week). Signature-before-TTL matters: expiry only means something once you know the token is authentic. Called by [[q:server/app.py::OrbitHandler._check_auth|_check_auth]] on every request when auth is enabled.""",

"server/auth.py::TokenAuth.verify#b1": """Shape check: split on `:` and demand exactly three parts — cheap structural rejection before any cryptography runs.""",

"server/auth.py::TokenAuth.verify#b2": """Destructure into `user`, `issued_at`, `signature` — trusting nothing yet; these are attacker-controlled strings until the signature check passes.""",

"server/auth.py::TokenAuth.verify#b3": """Recompute the expected signature over `user:issued_at` with the server key — the verification half of [[q:server/auth.py::TokenAuth._sign|_sign]]'s mint.""",

"server/auth.py::TokenAuth.verify#b4": """**The constant-time compare.** `hmac.compare_digest` examines every byte regardless of where a mismatch occurs, so timing can't leak how many leading bytes were correct — the difference between a secure check and `==`.""",

"server/auth.py::TokenAuth.verify#b5": """Parse the timestamp *after* signature validation (a forged token never gets here), converting `ValueError` from `int()` into a uniform [[q:server/auth.py::AuthError|AuthError]].""",

"server/auth.py::TokenAuth.verify#b6": """The TTL gate: tokens older than `TOKEN_TTL_SECONDS` (one week) are rejected even though authentic — bounding the damage window of a leaked token.""",

"server/auth.py::TokenAuth.verify#b7": """Success: return the username — the only exit that isn't a raise, so callers can trust any non-exception return.""",

# ============================================================ server/app.py
"server/app.py": """### `app.py` — where everything meets the network

The composition root: the only file in Orbit that imports all four collaborators. Three layers inside: [[q:server/app.py::build_router|build_router]] declares the API (seven endpoints as closures over a shared [[q:server/storage.py::JsonStore|JsonStore]]); [[q:server/app.py::OrbitHandler|OrbitHandler]] adapts Python's stdlib `BaseHTTPRequestHandler` to the router and — its real job — translates model exceptions into status codes (401/409/400/500); [[q:server/app.py::serve|serve]] assembles config → store → router → threaded server and blocks.

The exception-mapping table in [[q:server/app.py::OrbitHandler._handle|_handle]] is the file's best idea: handlers and models raise domain exceptions and *never think about HTTP*, keeping status-code policy in exactly one place. The stdlib-server choice (no Flask/FastAPI) is deliberate for a teaching sample: every byte of request handling is visible in this file.""",

"server/app.py::build_router": """**Declares Orbit's entire HTTP API and returns the populated [[q:server/router.py::Router|Router]].**

Each endpoint is a closure capturing `store` — dependency injection without a framework: handlers get their dependency from the enclosing scope, and testing means calling `build_router(fake_store)`. Every handler has the same shape, `(params, query, body) → (status, payload)`: pure request-to-response mapping, no `self`, no HTTP objects, trivially testable.

The route table at the bottom reads as API documentation: CRUD on `/api/tasks`, [[q:server/app.py::build_router.update_status|status transitions]] as a sub-resource POST, plus [[q:server/app.py::build_router.list_projects|projects]] and [[q:server/app.py::build_router.board_stats|stats]]. Handlers freely let model exceptions escape — [[q:server/app.py::OrbitHandler._handle|_handle]] owns the translation to status codes.""",

"server/app.py::build_router#b1": """Creates the empty [[q:server/router.py::Router|Router]] the closures below will be registered into — `store` arrives as the function argument and is captured by every handler.""",

"server/app.py::build_router#b2": """Defines [[q:server/app.py::build_router.list_tasks|list_tasks]] — see its own write-up for the query-parameter handling.""",
"server/app.py::build_router#b3": """Defines [[q:server/app.py::build_router.create_task|create_task]] — validation-by-construction, 201 on success.""",
"server/app.py::build_router#b4": """Defines [[q:server/app.py::build_router.get_task|get_task]] — the 404-on-None pattern.""",
"server/app.py::build_router#b5": """Defines [[q:server/app.py::build_router.update_status|update_status]] — the state-machine endpoint.""",
"server/app.py::build_router#b6": """Defines [[q:server/app.py::build_router.delete_task|delete_task]] — boolean-to-status-code mapping.""",
"server/app.py::build_router#b7": """Defines [[q:server/app.py::build_router.list_projects|list_projects]] — the simplest read endpoint.""",
"server/app.py::build_router#b8": """Defines [[q:server/app.py::build_router.board_stats|board_stats]] — dashboard aggregates.""",

"server/app.py::build_router#b9": """The route table: seven `router.add` calls binding methods and `{id}`-patterns to the closures above, then `return router`. Reads top-to-bottom as the API reference: list/create on the collection, get/delete on the item, status as a sub-resource, projects, stats.""",

"server/app.py::build_router.list_tasks": """**`GET /api/tasks[?status=…&project=…]`** — the board read. The `(query.get("status") or [None])[0]` idiom unwraps `parse_qs`'s list-valued dict (it returns `{"status": ["todo"]}`) while defaulting absent keys to `None`, which [[q:server/storage.py::JsonStore.list_tasks|list_tasks]] treats as "no filter". Returns 200 with tasks in the store's canonical order, serialized via [[q:server/models.py::Task.to_dict|to_dict]].""",

"server/app.py::build_router.create_task": """**`POST /api/tasks`** — creation, where *constructing the model is the validation*. [[q:server/models.py::Task.from_dict|Task.from_dict]] drops unknown keys and re-runs `__post_init__`; a bad title or priority raises [[q:server/models.py::ValidationError|ValidationError]] which [[q:server/app.py::OrbitHandler._handle|_handle]] turns into 400 — this handler has no validation code of its own. Persists via [[q:server/storage.py::JsonStore.upsert_task|upsert_task]] and returns **201** with the full task (including its generated id, which the client needs).""",

"server/app.py::build_router.get_task": """**`GET /api/tasks/{id}`** — single-task read. `{id}` arrives via the router's named-group params; a `None` from [[q:server/storage.py::JsonStore.get_task|get_task]] becomes an explicit 404-with-message here (miss is a *response*, not an exception).""",

"server/app.py::build_router.update_status": """**`POST /api/tasks/{id}/status`** — the endpoint the web client's Start/Finish/Archive buttons hit, and the HTTP face of the state machine.

Fetch (404 if absent) → [[q:server/models.py::Task.transition|transition]] with the body's status — note `body.get("status", "")`, so a missing field becomes a ValidationError from the model, not a KeyError — → persist → 200. An illegal move raises [[q:server/models.py::InvalidTransition|InvalidTransition]], which [[q:server/app.py::OrbitHandler._handle|_handle]] maps to **409 Conflict**; the web client shows that message verbatim in its error banner. Status is modeled as a sub-resource POST rather than a task PATCH precisely because transitions have *rules* — the URL shape advertises that.""",

"server/app.py::build_router.delete_task": """**`DELETE /api/tasks/{id}`** — maps [[q:server/storage.py::JsonStore.delete_task|delete_task]]'s boolean straight to 404-or-200, echoing the deleted id so clients can reconcile optimistic UI.""",

"server/app.py::build_router.list_projects": """**`GET /api/projects`** — the whole projects list, alphabetized by [[q:server/storage.py::JsonStore.list_projects|the store]]. Two lines; the simplest handler and a good first read.""",

"server/app.py::build_router.board_stats": """**`GET /api/stats`** — passes [[q:server/storage.py::JsonStore.stats|JsonStore.stats]] straight through: totals, per-status counts, project count. Feeds [[q:web/views.js::renderStats|renderStats]] in the header of the web UI.""",

"server/app.py::OrbitHandler": """**The stdlib-to-router adapter.** Python's `BaseHTTPRequestHandler` instantiates per connection and calls `do_GET`/`do_POST`/`do_DELETE`; those [[q:server/app.py::OrbitHandler.do_GET|three-line stubs]] all funnel into [[q:server/app.py::OrbitHandler._handle|_handle]], which owns dispatch, auth, and the exception→status-code table.

The `router`/`auth`/`config` collaborators arrive as *class attributes* set by [[q:server/app.py::serve|serve]] before the server starts — the pragmatic dodge for stdlib's awkward handler-instantiation contract (you hand the server a class, not an instance, so there's nowhere to pass constructor args). Plumbing helpers: [[q:server/app.py::OrbitHandler._send_json|_send_json]] (all responses), [[q:server/app.py::OrbitHandler._read_body|_read_body]] (safe JSON parse), [[q:server/app.py::OrbitHandler._check_auth|_check_auth]] (bearer verification, honoring the config kill-switch).""",

"server/app.py::OrbitHandler._send_json": """**Every byte Orbit sends passes through here**: serialize, `send_response(status)`, Content-Type/Content-Length headers, `Access-Control-Allow-Origin: *` (which is what lets the [[q:web/api.js::OrbitApi|web client]] call from another origin during development), write. One choke point = uniform responses and one place to add compression or logging later.""",

"server/app.py::OrbitHandler._read_body": """**Reads and parses the request body, defensively.** Missing/zero Content-Length → `{}` (GETs and bodyless POSTs are fine); unparseable JSON → [[q:server/models.py::ValidationError|ValidationError]], which the exception table turns into a clean 400 instead of a stack trace. Reads exactly `Content-Length` bytes — never blocks waiting for EOF on a keep-alive connection.""",

"server/app.py::OrbitHandler._read_body#b1": """Content-Length extraction with a double default: missing header → `0` via the `or 0` — the sentinel for "no body".""",
"server/app.py::OrbitHandler._read_body#b2": """The empty-body early return: zero length yields `{}` so handlers can call `body.get(...)` unconditionally.""",
"server/app.py::OrbitHandler._read_body#b3": """Bounded read of exactly `length` bytes, then `json.loads` with the decode error rewrapped as [[q:server/models.py::ValidationError|ValidationError]] — "client sent garbage" is a 400-class problem, and the mapping table already knows that.""",

"server/app.py::OrbitHandler._check_auth": """**Per-request auth gate.** Honors the `auth_disabled` config flag first (the sample ships open — flip `ORBIT_AUTH_DISABLED=false` to arm it); otherwise demands an `Authorization: Bearer …` header and hands the token to [[q:server/auth.py::TokenAuth.verify|TokenAuth.verify]]. Raises [[q:server/auth.py::AuthError|AuthError]] on any failure; [[q:server/app.py::OrbitHandler._handle|_handle]] maps it to 401. Runs *before* the body is read or the handler invoked — unauthenticated requests do minimum work.""",

"server/app.py::OrbitHandler._handle": """**The request pipeline, and the exception→status-code table that is this file's core idea.**

Parse URL → [[q:server/router.py::Router.dispatch|dispatch]] → miss? consult [[q:server/router.py::Router.allowed_methods|allowed_methods]] to answer 405-with-allowed-list vs 404 → hit? [[q:server/app.py::OrbitHandler._check_auth|auth]], invoke the handler with `(params, query, body)`, send its `(status, payload)`.

The `except` ladder encodes HTTP policy for the entire app: [[q:server/auth.py::AuthError|AuthError]]→401, [[q:server/models.py::InvalidTransition|InvalidTransition]]→409 (must precede its parent!), [[q:server/models.py::ValidationError|ValidationError]]→400, [[q:server/storage.py::StorageError|StorageError]]→500. Order matters because Python matches the first compatible clause — swap 409 and 400 and every illegal transition misreports as a validation error. Models raise domain truth; this ladder alone decides what that means in HTTP.""",

"server/app.py::OrbitHandler._handle#b1": """Parse the URL (path vs query string) and ask [[q:server/router.py::Router.dispatch|dispatch]] which handler owns this request — `handler is None` signals a routing miss.""",

"server/app.py::OrbitHandler._handle#b2": """The miss branch, done properly: if some *other* method matches this path, answer **405** with the `allowed` list (courtesy of [[q:server/router.py::Router.allowed_methods|allowed_methods]]); only if nothing matches at all is it a **404**.""",

"server/app.py::OrbitHandler._handle#b3": """The hit branch: auth → parse query (`parse_qs`) and body → invoke the closure → send its `(status, payload)`. Then the four-rung exception ladder (401/409/400/500) — the subclass-before-parent ordering of 409 above 400 is the one line a refactorer must not reorder.""",

"server/app.py::OrbitHandler.do_GET": """Stdlib hook for GET → [[q:server/app.py::OrbitHandler._handle|_handle]]. The naming (`do_GET`) is `BaseHTTPRequestHandler`'s contract, hence the noqa.""",
"server/app.py::OrbitHandler.do_POST": """Stdlib hook for POST → [[q:server/app.py::OrbitHandler._handle|_handle]] — same one-liner as its siblings; the method string is the only difference.""",
"server/app.py::OrbitHandler.do_DELETE": """Stdlib hook for DELETE → [[q:server/app.py::OrbitHandler._handle|_handle]]. Only these three verbs are wired; anything else gets stdlib's default 501.""",
"server/app.py::OrbitHandler.log_message": """**Silences stdlib's per-request stderr logging** by overriding it to a no-op — keeps the sample's console clean. The comment owns up: a real service would log structuredly instead of not at all.""",

"server/app.py::serve": """**The composition root: build everything, then block forever.**

Order tells the dependency story: [[q:shared/config.py::load_config|config]] → [[q:server/storage.py::JsonStore|store]] → [[q:server/app.py::build_router|router]] (closing over the store) → [[q:server/auth.py::TokenAuth|auth]] — all attached to [[q:server/app.py::OrbitHandler|OrbitHandler]] as class attributes (see that class for why) — then `ThreadingHTTPServer` (threaded so a slow client can't stall the board; safe because [[q:server/storage.py::JsonStore|JsonStore]] locks internally) and `serve_forever` with a KeyboardInterrupt → clean `shutdown`. Accepting an optional `config` parameter makes the whole server testable with injected settings.""",

"server/app.py::serve#b1": """Assembly: resolve config (parameter or [[q:shared/config.py::load_config|load_config]]), build the store, attach router/auth/config to the handler *class*, construct `ThreadingHTTPServer`, print the one startup line.""",

"server/app.py::serve#b2": """The blocking loop: `serve_forever()` until Ctrl-C, with the KeyboardInterrupt handler calling `shutdown()` so in-flight requests finish before exit.""",
}
