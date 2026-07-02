# Curated explanations: system, modules, README, shared/config.py, cli/.
# Written by Claude Fable 5 at build time. Syntax: [[q:<qname>|label]].
# flake8: noqa: E501

EXPLANATIONS: dict[str, str] = {

# ============================================================ L4 system
"": """## Orbit — a task tracker in three thin layers

Orbit is a deliberately small task tracker that shows a classic three-surface architecture: one storage core, consumed by two independent front ends.

**The shape of the system.** All state lives in a single JSON file owned by [[q:server/storage.py::JsonStore|JsonStore]]. Above it sit two peers that never talk to each other: the [[q:server|server]] module exposes the board over HTTP (routing in [[q:server/router.py|router.py]], transport in [[q:server/app.py|app.py]]), while the [[q:cli|cli]] module skips HTTP entirely and opens the same store directly — which is why the CLI works offline and why both surfaces can never disagree about what a task is. The browser client in [[q:web|web]] is the third surface: it talks to the server through the fetch wrapper in [[q:web/api.js|api.js]].

**Where the rules live.** Business rules are concentrated in [[q:server/models.py|models.py]]: a task's legal state changes are a small state machine (`todo → doing → done → archived`), enforced by [[q:server/models.py::Task.transition|Task.transition]] no matter which surface asks. Everything else — [[q:server/auth.py|HMAC token auth]], [[q:shared/config.py|layered config]] — is supporting cast.

**Reading order for newcomers:** start at [[q:server/models.py::Task|Task]] (the vocabulary), then [[q:server/app.py::build_router|build_router]] (the API surface), then follow one request down through [[q:server/router.py::Router.dispatch|Router.dispatch]] into storage.""",

# ============================================================ L3 modules
"server": """### `server/` — the HTTP API and every business rule

This module is Orbit's core: five files that split the classic web-service concerns so cleanly that each file has exactly one reason to change.

[[q:server/models.py|models.py]] defines *what* (task/project invariants and the status state machine); [[q:server/storage.py|storage.py]] defines *where* (atomic JSON persistence via [[q:server/storage.py::JsonStore|JsonStore]]); [[q:server/router.py|router.py]] defines *which handler* (pattern → handler dispatch); [[q:server/auth.py|auth.py]] defines *who* (stateless HMAC tokens); and [[q:server/app.py|app.py]] is the only file that knows about all the others, wiring them onto Python's stdlib HTTP server.

The dependency arrows only point downward — `app → {router, storage, models, auth}` and `storage → models` — so the lower layers can be tested without a running server. Note what's *absent*: no framework, no ORM, no middleware stack. The [[q:cli|cli]] module reuses the bottom two layers directly, which is the strongest hint that the layering is real and not decorative.""",

"cli": """### `cli/` — a second consumer that keeps the layering honest

One file, [[q:cli/orbit_cli.py|orbit_cli.py]], implements `orbit add / list / done / rm` with argparse. Its architectural significance outweighs its size: it imports [[q:server/models.py::Task|Task]] and [[q:server/storage.py::JsonStore|JsonStore]] straight from the server module and **bypasses HTTP entirely**, operating on the same JSON file the server serves.

Because both surfaces share the model layer, an illegal operation fails identically in both: [[q:cli/orbit_cli.py::cmd_done|cmd_done]] hits the same [[q:server/models.py::Task.transition|Task.transition]] state machine that the web client triggers through the API. If you're auditing whether "business logic lives in one place" is actually true in a codebase, a second entry point like this is exactly where to look.""",

"web": """### `web/` — a framework-free browser client

Four ES modules totalling ~300 lines that render the task board with plain DOM calls — the sample's demonstration that one-directional data flow is an idea, not a framework feature.

The layering mirrors the server's: [[q:web/api.js|api.js]] is the transport (fetch wrapper, typed errors), [[q:web/dom.js|dom.js]] is infrastructure (a 20-line hyperscript helper, [[q:web/dom.js::debounce|debounce]]), [[q:web/views.js|views.js]] is pure state→DOM rendering with zero fetches, and [[q:web/app.js|app.js]] owns the loop: user action → [[q:web/api.js::OrbitApi|OrbitApi]] call → [[q:web/app.js::OrbitApp.refresh|refresh]] → full redraw via [[q:web/views.js::renderTaskList|renderTaskList]].

There is no diffing and no state subscription machinery: the board is small, so [[q:web/app.js::OrbitApp.render|render]] rebuilds the whole DOM each time. That's a legitimate engineering trade at this scale — the interesting question for a reader is where that trade stops being legitimate.""",

"shared": """### `shared/` — one config loader, two consumers

A single file, [[q:shared/config.py|config.py]], holding the settings logic both entry points share. [[q:server/app.py::serve|The server]] and [[q:cli/orbit_cli.py::main|the CLI]] each call [[q:shared/config.py::load_config|load_config]] at startup, so `ORBIT_DATA_FILE=/tmp/x.json` redirects *both* surfaces at once — the property that keeps them operating on the same board.

Precedence is defaults ← `orbit.json` ← `ORBIT_*` env vars, merged into a frozen [[q:shared/config.py::Config|Config]] dataclass. Freezing matters: config is read once and can't drift mid-process.""",

# ============================================================ files
"README.md": """### `README.md`

The sample repo's own description: what Orbit is (a real, small task tracker), why it ships inside CodeAtlas (to demonstrate all five abstraction levels on launch), and a level-by-level tour — L4 system shape down to L0 statement blocks. Written for humans browsing the sample; the code never reads it.""",

"shared/config.py": """### `config.py` — layered configuration

Implements the classic three-layer config pattern in ~60 lines: hardcoded `DEFAULTS` → optional `orbit.json` file ([[q:shared/config.py::_read_config_file|_read_config_file]]) → `ORBIT_*` environment variables ([[q:shared/config.py::_env_overrides|_env_overrides]]), merged by [[q:shared/config.py::load_config|load_config]] into a frozen [[q:shared/config.py::Config|Config]] dataclass.

Two details worth noticing. First, type coercion is driven *by the default's type*: because `DEFAULTS["port"]` is an int, `ORBIT_PORT=4821` is parsed with `int()`; because `auth_disabled` is a bool, `"yes"/"on"/"1"` all work. Second, unknown keys in `orbit.json` are silently dropped by the final `known = {…}` filter — a forgiving choice that prevents a stale config file from crashing startup, at the cost of hiding typos. Consumed by [[q:server/app.py::serve|serve]] and [[q:cli/orbit_cli.py::main|main]].""",

"cli/orbit_cli.py": """### `orbit_cli.py` — the command-line surface

A complete argparse CLI in one file: `add`, `list`, `done`, `rm`. The pattern is textbook and worth copying: [[q:cli/orbit_cli.py::build_parser|build_parser]] declares subcommands and binds each to a `cmd_*` function via `set_defaults(fn=…)`, so [[q:cli/orbit_cli.py::main|main]] is four lines — parse, load config, open store, call `args.fn`.

Every command receives the same [[q:server/storage.py::JsonStore|JsonStore]] the HTTP server uses (no HTTP round-trip), and error handling is uniform: `cmd_*` functions print to stderr and return exit codes instead of raising, so scripting `orbit` in a shell behaves properly. Nice touches: [[q:cli/orbit_cli.py::cmd_done|cmd_done]] accepts unique id *prefixes* like git does, and [[q:cli/orbit_cli.py::format_table|format_table]] renders aligned output with zero dependencies.""",

# ============================================================ cli functions
"cli/orbit_cli.py::format_age": """**Turns an epoch timestamp into a compact age like `42s`, `7m`, `3h`, `5d`** — the `age` column in [[q:cli/orbit_cli.py::cmd_list|cmd_list]]'s table.

It walks three (limit, suffix) pairs — 60s, 3600s, 86400s — and returns at the first bucket the delta fits in; anything ≥1 day falls through to `d`. The `max(0, …)` guards against clock skew producing negative ages. The inner expression is denser than it needs to be (the seconds case is special-cased inside the loop) — a candidate for simplification if you touch this file.""",

"cli/orbit_cli.py::format_table": """**Renders rows as an aligned fixed-width text table** — the zero-dependency alternative to `tabulate` that [[q:cli/orbit_cli.py::cmd_list|cmd_list]] uses.

Two passes: first compute each column's width as the max of header and cell lengths, then emit header, a dashed rule, and data rows through the nested [[q:cli/orbit_cli.py::format_table.line|line]] closure, which left-justifies each cell to its column width. Purely functional — takes lists, returns a string, no printing. Column count is assumed consistent across rows; a ragged row would raise `IndexError`.""",

"cli/orbit_cli.py::format_table#b1": """Initializes `widths` from the headers — every column starts at least as wide as its title, so short data never truncates the header row.""",

"cli/orbit_cli.py::format_table#b2": """The measuring pass of [[q:cli/orbit_cli.py::format_table|format_table]]: for every cell, widen that column to fit the longest value seen so far. After this loop `widths[i]` is the final width of column `i`.""",

"cli/orbit_cli.py::format_table#b3": """Assembly: defines the [[q:cli/orbit_cli.py::format_table.line|line]] closure (which captures `widths`), then builds the output — header line, a `---` rule sized per column, and one line per row — joined with newlines.""",

"cli/orbit_cli.py::format_table.line": """**Closure that formats one row**: pads each cell to its column's width (`ljust`) and joins with two spaces. Captures `widths` from the enclosing [[q:cli/orbit_cli.py::format_table|format_table]] scope, which is why it's defined after both measuring passes.""",

"cli/orbit_cli.py::cmd_add": """**Handler for `orbit add "title" [--priority p]`** — creates a task and persists it.

Constructing [[q:server/models.py::Task|Task]] is the validation step: `__post_init__` normalizes the title and checks the priority, raising [[q:server/models.py::ValidationError|ValidationError]] for bad input, which this handler converts to a stderr message and exit code 1. On success it calls [[q:server/storage.py::JsonStore.upsert_task|upsert_task]] (which saves to disk immediately) and echoes the new task's short id — the id you'll pass to `orbit done` later.""",

"cli/orbit_cli.py::cmd_add#b1": """The guarded construction: `Task(title=…, priority=…)` runs the model's validators; an invalid title or priority raises before anything touches the disk, and the `except` converts it to a clean CLI error (message → stderr, `return 1`).""",

"cli/orbit_cli.py::cmd_add#b2": """The success path: persist via [[q:server/storage.py::JsonStore.upsert_task|upsert_task]], print `added <id> <title>` for the user, and return exit code 0.""",

"cli/orbit_cli.py::cmd_list": """**Handler for `orbit list [--status s]`** — prints the board as a table.

Delegates filtering *and* ordering to [[q:server/storage.py::JsonStore.list_tasks|JsonStore.list_tasks]] (urgent-first, then newest-first), so the CLI shows tasks in exactly the same order as the web board. Empty results get a friendly message rather than a bare table header. Each row is `[id, status, priority, age, title]` with age humanized by [[q:cli/orbit_cli.py::format_age|format_age]], rendered by [[q:cli/orbit_cli.py::format_table|format_table]].""",

"cli/orbit_cli.py::cmd_list#b1": """Fetch: one call to [[q:server/storage.py::JsonStore.list_tasks|list_tasks]] with the optional `--status` filter — the store does the filtering and sorting, not the CLI.""",

"cli/orbit_cli.py::cmd_list#b2": """The empty-board early exit: prints `no tasks` (mentioning the status filter if one was active) and returns 0 — an empty list is not an error.""",

"cli/orbit_cli.py::cmd_list#b3": """Formatting: builds one row per task (id, status, priority, [[q:cli/orbit_cli.py::format_age|age]], title) and prints them through [[q:cli/orbit_cli.py::format_table|format_table]].""",

"cli/orbit_cli.py::cmd_done": """**Handler for `orbit done <id-or-prefix>`** — the CLI's most interesting handler because of two behaviors.

First, git-style prefix matching: if the exact id misses, it scans [[q:server/storage.py::JsonStore.list_tasks|list_tasks]] for tasks whose id *starts with* the argument and accepts only a unique match — ambiguous or absent prefixes are errors. Second, the transition itself goes through [[q:server/models.py::Task.transition|Task.transition]], so marking an archived task "done" fails with the same state-machine error the HTTP API would return (as a 409). Persists via [[q:server/storage.py::JsonStore.upsert_task|upsert_task]] only after the transition succeeds.""",

"cli/orbit_cli.py::cmd_done#b1": """Optimistic exact lookup: [[q:server/storage.py::JsonStore.get_task|get_task]] with the argument as-is; `None` here doesn't fail yet — it falls through to prefix matching.""",

"cli/orbit_cli.py::cmd_done#b2": """The prefix-match fallback: filters all tasks by `id.startswith(args.id)` and demands exactly one hit — zero or several is an error (`no unique task`), because guessing which task the user meant would be worse than asking them to type another character.""",

"cli/orbit_cli.py::cmd_done#b3": """The guarded transition: [[q:server/models.py::Task.transition|transition('done')]] enforces the state machine (e.g. `archived → done` is illegal); a [[q:server/models.py::ValidationError|ValidationError]] becomes a stderr message and exit 1 without saving anything.""",

"cli/orbit_cli.py::cmd_done#b4": """The commit: only after a legal transition does [[q:server/storage.py::JsonStore.upsert_task|upsert_task]] write the change, then the handler echoes `done <id> <title>`.""",

"cli/orbit_cli.py::cmd_rm": """**Handler for `orbit rm <id>`** — deletes by exact id. [[q:server/storage.py::JsonStore.delete_task|delete_task]] returns whether anything was removed, and that boolean maps directly to the exit code: 0 with a confirmation, or 1 with `no task '<id>'` on stderr. Unlike [[q:cli/orbit_cli.py::cmd_done|cmd_done]], deletion deliberately does *not* accept prefixes — destructive operations demand the full id.""",

"cli/orbit_cli.py::build_parser": """**Declares the entire CLI grammar** — four subcommands, their flags, and their handlers — in one place.

The binding trick is `set_defaults(fn=cmd_*)`: each subparser stores its handler function in the parsed namespace, so [[q:cli/orbit_cli.py::main|main]] can invoke `args.fn(store, args)` without a dispatch table or if/elif chain. Adding a fifth command means adding one block here and one `cmd_*` function — nothing else changes. `choices=` on `--priority` and `--status` makes argparse reject bad values before any Orbit code runs.""",

"cli/orbit_cli.py::build_parser#b1": """Root parser setup: program name `orbit`, description, and a *required* subcommand — running bare `orbit` prints usage instead of doing something implicit.""",

"cli/orbit_cli.py::build_parser#b2": """The `add` subcommand: positional `title`, `--priority` restricted by `choices=` to the four levels [[q:server/models.py|models.py]] accepts, handler bound to [[q:cli/orbit_cli.py::cmd_add|cmd_add]].""",

"cli/orbit_cli.py::build_parser#b3": """The `list` subcommand: optional `--status` filter (choices mirror the model's `STATUSES`), bound to [[q:cli/orbit_cli.py::cmd_list|cmd_list]].""",

"cli/orbit_cli.py::build_parser#b4": """The `done` subcommand: takes an id **or unique prefix** (the resolution logic lives in [[q:cli/orbit_cli.py::cmd_done|cmd_done]], not here), bound to that handler.""",

"cli/orbit_cli.py::build_parser#b5": """The `rm` subcommand (exact id only, bound to [[q:cli/orbit_cli.py::cmd_rm|cmd_rm]]) and the `return p` that hands the finished parser back to [[q:cli/orbit_cli.py::main|main]].""",

"cli/orbit_cli.py::main": """**The four-line entry point**: parse argv via [[q:cli/orbit_cli.py::build_parser|build_parser]], load shared settings with [[q:shared/config.py::load_config|load_config]], open the [[q:server/storage.py::JsonStore|JsonStore]] at the configured `data_file`, and tail-call the selected `args.fn` handler, propagating its int as the process exit code. Because config comes from the same loader the server uses, CLI and server always agree on which JSON file is the board.""",
}
