# Curated explanations: web/* (browser client).
# Written by Claude Fable 5 at build time. Syntax: [[q:<qname>|label]].
# flake8: noqa: E501

EXPLANATIONS: dict[str, str] = {

# ============================================================ web/api.js
"web/api.js": """### `api.js` — the transport layer, and the only file that knows fetch exists

Exports [[q:web/api.js::OrbitApi|OrbitApi]] (five endpoint methods over one [[q:web/api.js::OrbitApi.request|request]] core) and [[q:web/api.js::ApiError|ApiError]] (a typed error carrying the HTTP status and the server's message).

The contract it gives the rest of the client: *every* method returns parsed JSON or throws ApiError — so [[q:web/app.js|app.js]] never touches `fetch`, headers, or status codes. When [[q:server/app.py::build_router.update_status|the server]] answers 409 for an illegal transition, the model's own error message rides the ApiError up to the UI banner unchanged: the state machine in [[q:server/models.py::Task.transition|Task.transition]] is effectively speaking directly to the user.""",

"web/api.js::ApiError": """**Typed error for non-2xx responses**: carries `status` (the HTTP code) and the server's `error` message as `message`. Being a distinct class lets [[q:web/app.js::OrbitApp.refresh|refresh]] distinguish "the server said no" (show its message) from "the server is unreachable" (generic banner) with one `instanceof`.""",

"web/api.js::ApiError.constructor": """Standard Error-subclass boilerplate done right: call `super(message)` so stack traces work, fix up `name` for readable console output, attach the `status` code for programmatic handling.""",

"web/api.js::OrbitApi": """**The fetch client.** One core method, [[q:web/api.js::OrbitApi.request|request]], plus five one-liner endpoint wrappers ([[q:web/api.js::OrbitApi.listTasks|listTasks]], [[q:web/api.js::OrbitApi.createTask|createTask]], [[q:web/api.js::OrbitApi.setStatus|setStatus]], [[q:web/api.js::OrbitApi.deleteTask|deleteTask]], [[q:web/api.js::OrbitApi.stats|stats]]) that mirror the server's route table in [[q:server/app.py::build_router|build_router]] one-for-one — reading the two side by side shows the whole wire contract.

Constructor takes a base URL (trailing slash stripped once, so path concatenation can't double-slash) and an optional bearer token for when the server's [[q:server/app.py::OrbitHandler._check_auth|auth gate]] is armed.""",

"web/api.js::OrbitApi.constructor": """Stores the normalized base URL — `replace(/\\/$/, "")` trims one trailing slash so `baseUrl + path` is always well-formed — and the optional token (`null` = anonymous, matching the sample's auth-disabled default).""",

"web/api.js::OrbitApi.request": """**The single funnel for every HTTP call the client makes.**

Builds JSON headers (plus `Authorization: Bearer …` when a token is set), serializes the body only when one is given (`undefined` keeps GETs bodyless), fetches, then applies the two-step response rule: parse JSON *tolerantly* (`.catch(() => ({}))` — an empty or non-JSON error body still yields an object), then throw [[q:web/api.js::ApiError|ApiError]] with the server's `error` field on any non-2xx. Success returns parsed data. Centralizing this means retry logic, timeouts, or auth refresh would each be a one-place change.""",

"web/api.js::OrbitApi.request#b1": """Header assembly: JSON content type unconditionally, Authorization only when a token exists — the conditional keeps anonymous requests clean.""",
"web/api.js::OrbitApi.request#b2": """The fetch call. `body === null ? undefined : JSON.stringify(body)` is deliberate: passing `undefined` (not `"null"`!) to fetch omits the body entirely for GET/DELETE.""",
"web/api.js::OrbitApi.request#b3": """Tolerant parse: `res.json().catch(() => ({}))` — error responses might be empty or non-JSON, and the error path must not itself throw a parse error.""",
"web/api.js::OrbitApi.request#b4": """The status gate: non-`ok` becomes a thrown [[q:web/api.js::ApiError|ApiError]] carrying the server's message when present, `HTTP <code>` otherwise — the server's [[q:server/models.py|model-layer]] error text survives to the UI.""",
"web/api.js::OrbitApi.request#b5": """The success exit: parsed JSON, already an object — callers destructure immediately.""",

"web/api.js::OrbitApi.listTasks": """**`GET /api/tasks[?status=…]`** — the board read behind [[q:web/app.js::OrbitApp.refresh|refresh]]. Encodes the optional status filter with `encodeURIComponent`; omits the query string entirely when unfiltered.""",
"web/api.js::OrbitApi.createTask": """**`POST /api/tasks`** with `{title, priority}` — the server constructs and validates the [[q:server/models.py::Task|Task]]; a bad title comes back as a 400 → thrown [[q:web/api.js::ApiError|ApiError]].""",
"web/api.js::OrbitApi.setStatus": """**`POST /api/tasks/{id}/status`** — the wire form of a state-machine move; 409s from [[q:server/models.py::Task.transition|Task.transition]] surface here as ApiErrors that [[q:web/app.js::OrbitApp.advance|advance]] shows in the banner.""",
"web/api.js::OrbitApi.deleteTask": """**`DELETE /api/tasks/{id}`** — used by the ✕ button via [[q:web/app.js::OrbitApp.remove|remove]].""",
"web/api.js::OrbitApi.stats": """**`GET /api/stats`** — dashboard numbers from [[q:server/storage.py::JsonStore.stats|JsonStore.stats]], fetched in parallel with tasks during [[q:web/app.js::OrbitApp.refresh|refresh]].""",

# ============================================================ web/dom.js
"web/dom.js": """### `dom.js` — the 40 lines that replace a framework

Four utilities: [[q:web/dom.js::el|el]] (hyperscript element builder — the workhorse), [[q:web/dom.js::clear|clear]] (empty a node), [[q:web/dom.js::fmtDate|fmtDate]] (locale timestamp), [[q:web/dom.js::debounce|debounce]] (burst-collapser for the search box).

Everything [[q:web/views.js|views.js]] renders is built with `el`, so the app's entire DOM creation has one code path. No dependencies, no globals; each function is independently understandable — which is exactly the pedagogical point of this file.""",

"web/dom.js::el": """**Hyperscript in twenty lines**: `el("button", {class: "btn", onclick: fn}, "Save")` → a live element.

The attrs convention: keys starting with `on` + function values become `addEventListener` bindings (so `onclick` here is a listener, *not* the HTML attribute — no string-eval, and multiple handlers could coexist); `null`/`undefined` values are skipped (callers can pass conditional attributes without branching); the rest go through `setAttribute`. Children are `.flat()`-tened (arrays from `.map` nest without spreading), and raw strings become text nodes — never HTML, which makes this builder **XSS-safe by construction**: a task titled `<script>…` renders as literal text.""",

"web/dom.js::el#b1": """`document.createElement(tag)` — the element that everything below decorates.""",
"web/dom.js::el#b2": """The attrs loop with its three-way convention: `on*` + function → listener; null/undefined → skipped; everything else → `setAttribute`. The skip rule is what lets [[q:web/views.js|views]] pass optional attributes inline.""",
"web/dom.js::el#b3": """Children handling: `.flat()` so array-valued children (a `.map()` result) nest naturally; `instanceof Node` decides append-as-is vs `createTextNode` — the text-node path is the XSS safety.""",
"web/dom.js::el#b4": """Return the finished node — `el` calls compose, so whole subtrees build as one nested expression.""",

"web/dom.js::clear": """**Removes every child of a node** via the `while (firstChild) removeChild` loop — unlike `innerHTML = ""` it also detaches listeners cleanly. [[q:web/app.js::OrbitApp.render|render]] calls this before each full redraw.""",

"web/dom.js::fmtDate": """**Epoch seconds → "3:07 PM, Jun 12"** via `toLocaleString` with explicit options — respects the user's locale; note the `* 1000` (the server speaks seconds from Python's `time.time()`, JS wants milliseconds). Used for task rows in [[q:web/views.js::renderTaskRow|renderTaskRow]].""",

"web/dom.js::debounce": """**Classic trailing-edge debounce**: each call cancels the pending timer and re-arms it, so `fn` runs once, `wait` ms after the burst ends. The timer id lives in the closure — each debounced function is independent. Wraps the filter-box handler in [[q:web/app.js::OrbitApp.constructor|OrbitApp's constructor]] so a fast typist triggers one re-render, not ten.""",

# ============================================================ web/views.js
"web/views.js": """### `views.js` — pure rendering: state in, DOM out

Every function here is a pure transformation to DOM built with [[q:web/dom.js::el|el]]: no fetches, no globals, no state — behavior arrives as callback parameters (`onAdvance`, `onDelete`) that [[q:web/app.js|app.js]] injects. That inversion is the file's design lesson: views decide *what a click means structurally*, the app decides *what it does*.

Pieces: [[q:web/views.js::renderTaskRow|renderTaskRow]] (one task with its action buttons), [[q:web/views.js::renderTaskList|renderTaskList]] (the three-column board), [[q:web/views.js::renderStats|renderStats]] (header counts), [[q:web/views.js::renderError|renderError]] (dismissible banner), [[q:web/views.js::priorityBadge|priorityBadge]] (colored pill). The `STATUS_FLOW` map at the top mirrors the *happy path* of the server's [[q:server/models.py|state machine]] — the UI offers only the forward arrow; the server remains the enforcer.""",

"web/views.js::priorityBadge": """**Priority pill**: a `<span>` whose class ends with the priority name (`badge-urgent`…), so CSS owns the color mapping and adding a priority means a stylesheet edit, not a code edit.""",

"web/views.js::renderTaskRow": """**One task → one `<li>`**: title, [[q:web/views.js::priorityBadge|priority badge]], [[q:web/dom.js::fmtDate|formatted date]], and the action buttons.

The advance button is *derived, not stored*: `STATUS_FLOW[task.status]` names the next status (`todo→doing→done→archived`) and `STATUS_LABEL` the verb ("Start"/"Finish"/"Archive"); archived tasks get no button because the flow map has no entry — UI possibilities stay in lockstep with the data. Clicks call the injected `onAdvance`/`onDelete` callbacks; the row itself never talks to the API.""",

"web/views.js::renderTaskRow#b1": """Look up the task's next status in `STATUS_FLOW` — `undefined` for `archived` (terminal), which the next block uses to decide whether an advance button exists at all.""",
"web/views.js::renderTaskRow#b2": """Conditionally build the advance button, labeled by the *current* status ("Start" for todo, "Finish" for doing, "Archive" for done), wired to `onAdvance(task, next)`.""",
"web/views.js::renderTaskRow#b3": """The delete button (✕) — always present, wired to `onDelete(task)`; deletion, unlike advancing, has no state-machine restrictions.""",
"web/views.js::renderTaskRow#b4": """Assemble the `<li>`: status-bearing classes (`task-doing` etc. drive the CSS), a `data-id` for debugging, main span (title + badge + date) and the actions span.""",

"web/views.js::renderTaskList": """**The whole board**: buckets tasks into `todo/doing/done` columns (archived is deliberately absent — this view shows the *active* board), then renders each as a `<section>` with a counted heading and a `<ul>` of [[q:web/views.js::renderTaskRow|rows]]. Handlers thread through untouched — this function is pure plumbing between state shape and DOM shape.""",

"web/views.js::renderTaskList#b1": """The three-bucket accumulator — object literal keyed by status, insertion order = column order on screen.""",
"web/views.js::renderTaskList#b2": """Bucket loop: each task lands in its status's array; the `if` guard silently drops archived tasks (and any unknown status) from the board view.""",
"web/views.js::renderTaskList#b3": """DOM assembly: `Object.entries → map` into `<section>` columns — heading with live count, then the `<ul>` of mapped [[q:web/views.js::renderTaskRow|rows]]; the nested-array children flatten inside [[q:web/dom.js::el|el]].""",

"web/views.js::renderStats": """**Header strip from the `/api/stats` payload**: bold total plus a `todo: 3 · doing: 1 · …` breakdown joined with middots. Trusts the server's shape guarantee (all four statuses always present — see [[q:server/storage.py::JsonStore.stats|JsonStore.stats]]), so no missing-key defensiveness needed.""",

"web/views.js::renderError": """**The dismissible red banner.** Message plus a dismiss button whose behavior is the injected `onDismiss` callback — [[q:web/app.js::OrbitApp.render|the app]] passes "clear error state and re-render". Displays both client-side failures and server messages like the 409 text from an illegal [[q:server/models.py::Task.transition|transition]].""",

# ============================================================ web/app.js
"web/app.js": """### `app.js` — the loop that owns everything

The client's brain: [[q:web/app.js::OrbitApp|OrbitApp]] holds the single state bag (from [[q:web/app.js::createState|createState]]) and runs the one-directional cycle — user action → [[q:web/api.js::OrbitApi|API call]] → [[q:web/app.js::OrbitApp.refresh|refresh]] re-fetches everything → [[q:web/app.js::OrbitApp.render|render]] rebuilds the DOM from scratch.

Re-fetch-then-redraw (instead of patching local state optimistically) trades a round-trip for a guarantee: the screen always shows what the server persisted, and error handling collapses to one pattern. [[q:web/app.js::bootstrap|bootstrap]] mounts the app on `#orbit-root`, handling the DOM-ready race at import time. Wholesale redraw is O(board size) — fine here, and the honest answer to "when do I need a framework?" is "when this stops being fine".""",

"web/app.js::createState": """**The state bag factory**: `tasks`, `stats`, `error`, `filter` — four fields, one object, no observers or reducers. Called once in [[q:web/app.js::OrbitApp.constructor|the constructor]]; a factory (rather than a literal there) keeps the initial-state shape documented and reusable.""",

"web/app.js::OrbitApp": """**The controller class.** Owns the root node, the [[q:web/api.js::OrbitApi|API client]], and the state; every user-triggered mutation is an async method ([[q:web/app.js::OrbitApp.addTask|addTask]], [[q:web/app.js::OrbitApp.advance|advance]], [[q:web/app.js::OrbitApp.remove|remove]]) following one rhythm: call the API, then [[q:web/app.js::OrbitApp.refresh|refresh]]; on failure, [[q:web/app.js::OrbitApp.showError|showError]]. Reads split between [[q:web/app.js::OrbitApp.visibleTasks|visibleTasks]] (filter application) and [[q:web/app.js::OrbitApp.render|render]] (full redraw). Note what it *doesn't* do: build DOM (that's [[q:web/views.js|views.js]]) or speak HTTP (that's [[q:web/api.js|api.js]]).""",

"web/app.js::OrbitApp.constructor": """Wires the collaborators: root node, injected-or-default [[q:web/api.js::OrbitApi|OrbitApi]] (injectable for testing), fresh state from [[q:web/app.js::createState|createState]], and the search handler pre-wrapped in [[q:web/dom.js::debounce|debounce]] — lowercasing the query once here so [[q:web/app.js::OrbitApp.visibleTasks|visibleTasks]] compares case-insensitively without re-lowering per keystroke.""",

"web/app.js::OrbitApp.refresh": """**The read half of the loop — and the app's only data entry point.** Fetches tasks and stats concurrently (`Promise.all` — one round-trip latency, not two), commits both to state, clears any stale error; on failure, distinguishes [[q:web/api.js::ApiError|ApiError]] (show the server's words) from network failure ("cannot reach the Orbit server"). Ends with [[q:web/app.js::OrbitApp.render|render]] *unconditionally* — success and failure both repaint, so the screen never shows stale state silently.""",

"web/app.js::OrbitApp.refresh#b1": """The try/catch around the parallel fetch: `Promise.all` destructured straight into state on success (plus `error = null` — recovery clears old banners); the catch's `instanceof ApiError` picks between the server's message and the generic unreachable text.""",
"web/app.js::OrbitApp.refresh#b2": """The unconditional [[q:web/app.js::OrbitApp.render|render]] — outside the try/catch on purpose: whatever just happened, paint it.""",

"web/app.js::OrbitApp.addTask": """**Create flow**: trim-and-ignore empty input (matching the server's [[q:server/models.py::validate_title|validate_title]] cheaply on the client — but the server still enforces), then `createTask` → [[q:web/app.js::OrbitApp.refresh|refresh]]. The refetch, not a local push, is what makes the new task appear with its server-assigned id and correct sort position.""",

"web/app.js::OrbitApp.addTask#b1": """The client-side guard: whitespace-only titles return early — no request, no error banner; the authoritative check still lives server-side.""",
"web/app.js::OrbitApp.addTask#b2": """The standard mutation rhythm: API call, refresh on success, [[q:web/app.js::OrbitApp.showError|showError]] on failure — the same three beats as [[q:web/app.js::OrbitApp.advance|advance]] and [[q:web/app.js::OrbitApp.remove|remove]].""",

"web/app.js::OrbitApp.advance": """**Moves a task forward** (Start/Finish/Archive buttons → [[q:web/api.js::OrbitApi.setStatus|setStatus]]). The catch matters here more than anywhere: an illegal move answered 409 by [[q:server/app.py::build_router.update_status|the server]] surfaces the state machine's own explanation in the banner — the UI's flow map and the server's rules are kept honest by the server having the last word.""",

"web/app.js::OrbitApp.remove": """**Delete flow** (✕ → [[q:web/api.js::OrbitApi.deleteTask|deleteTask]] → refresh). Same rhythm as its siblings; a 404 (someone else deleted it first) shows in the banner and the refresh reconciles the board anyway.""",

"web/app.js::OrbitApp.showError": """**One-line error path**: stash the message (falling back to `String(err)` for non-Error throwables), re-render. Every mutation's catch funnels here — one banner, one behavior.""",

"web/app.js::OrbitApp.visibleTasks": """**Applies the search filter**: empty filter short-circuits to the full list (no copy); otherwise case-insensitive `includes` on titles, using the query already lowercased by the constructor's debounced handler. Called only by [[q:web/app.js::OrbitApp.render|render]] — filtering is a *view* concern and never mutates `state.tasks`.""",

"web/app.js::OrbitApp.render": """**The full redraw: state → screen, wholesale.** [[q:web/dom.js::clear|clear]] the root, then append in fixed order: error banner (if any), stats strip (if loaded), the add/search form, and the board via [[q:web/views.js::renderTaskList|renderTaskList]] fed by [[q:web/app.js::OrbitApp.visibleTasks|visibleTasks]] — with the mutation callbacks (`onAdvance`, `onDelete`) injected as arrows binding back to this instance. No diffing; every call builds every node. The honest trade: O(board) work per paint buys zero reconciliation bugs.""",

"web/app.js::OrbitApp.render#b1": """Wipe the root with [[q:web/dom.js::clear|clear]] — the redraw starts from a blank slate every time.""",
"web/app.js::OrbitApp.render#b2": """Conditional prefix sections: the [[q:web/views.js::renderError|error banner]] (whose dismiss callback clears state and re-renders) and the [[q:web/views.js::renderStats|stats strip]] once stats have loaded.""",
"web/app.js::OrbitApp.render#b3": """The form: new-task input + filter input + Add button. `onsubmit` prevents the browser's page reload, reads the title input, delegates to [[q:web/app.js::OrbitApp.addTask|addTask]], clears the field; the filter input feeds the debounced search from the constructor.""",
"web/app.js::OrbitApp.render#b4": """The board: [[q:web/views.js::renderTaskList|renderTaskList]] over the filtered tasks, with `onAdvance`/`onDelete` arrows closing over `this` — the point where pure views get wired to app behavior.""",

"web/app.js::bootstrap": """**Mount function**: find `#orbit-root`, construct [[q:web/app.js::OrbitApp|OrbitApp]], kick off the first [[q:web/app.js::OrbitApp.refresh|refresh]], return the instance (handy for console poking). The module-level code below it handles the classic race: if the document is already parsed, run now; otherwise wait for `DOMContentLoaded` — correct regardless of when the script loads.""",
}
