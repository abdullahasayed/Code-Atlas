# Orbit — sample repository

Orbit is a small task tracker bundled with CodeAtlas as its demo codebase.
It is a real, coherent program (not lorem-ipsum code): a Python HTTP API with
routing, JSON persistence, and token auth; a vanilla-JS web client; and a CLI.

It exists so CodeAtlas can demonstrate every abstraction level on launch:

- **L4** — the system: three subsystems (`server`, `web`, `cli`) sharing
  `shared/` config, with the dependency arrows between them.
- **L3** — modules: e.g. `server/` and its five collaborating files.
- **L2** — files & classes: `router.py`, the `Router` class…
- **L1** — functions: `Router.dispatch`, `JsonStore.upsert_task`…
- **L0** — statement blocks inside those functions.

Every unit in this repo ships with a curated, cross-linked explanation in the
CodeAtlas cache, written at build time by the model acting as the LLM backend.
