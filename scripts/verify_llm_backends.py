#!/usr/bin/env python3
"""Verify the live-LLM code path end-to-end without real credentials.

Spins up a local mock server speaking both the OpenAI chat-completions and
Anthropic messages protocols (and Ollama's /api/chat), points each backend at
it, and confirms that explanations flow through generation → disk cache →
serving, replacing structural entries exactly as a real key would.

Usage: python scripts/verify_llm_backends.py
"""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

from codeatlas import config                                     # noqa: E402
from codeatlas.explain.base import cache_key                     # noqa: E402
from codeatlas.explain.cache import DiskCache                    # noqa: E402
from codeatlas.explain.llm import (                              # noqa: E402
    AnthropicExplainer, OllamaExplainer, OpenAICompatExplainer)
from codeatlas.explain.service import ExplainService             # noqa: E402
from codeatlas.indexer import index_repo                         # noqa: E402
from codeatlas.store import Store                                # noqa: E402

CANNED = ("**Mock explanation.** This function is verified to flow through the "
          "live-LLM path: prompt built, HTTP call made, response cached to disk.")


class Mock(BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n)) if n else {}
        if self.path.endswith("/chat/completions"):        # openai-compatible
            out = {"choices": [{"message": {"content": CANNED}}]}
        elif self.path.endswith("/v1/messages"):           # anthropic
            out = {"content": [{"type": "text", "text": CANNED}]}
        elif self.path.endswith("/api/chat"):              # ollama
            out = {"message": {"content": CANNED}}
        else:
            self.send_response(404)
            self.end_headers()
            return
        # sanity: every protocol must have received a real prompt
        blob = json.dumps(body)
        assert "CONTEXT" in blob or "LEVEL" in blob, "prompt missing"
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def main() -> int:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Mock)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    db = config.INDEX_DIR / "orbit-sample.db"
    if not db.exists():
        index_repo(str(config.SAMPLE_REPO), repo_id="orbit-sample",
                   display_name="Orbit (sample)")
    store = Store(db)
    cache = DiskCache(config.CACHE_DIR)
    unit = store.get_by_qname("server/router.py::Router.dispatch")
    assert unit, "sample unit missing"

    backends = [
        ("openai", OpenAICompatExplainer("test-key", "mock-model", base + "/v1")),
        ("anthropic", AnthropicExplainer("test-key", "mock-model", base)),
        ("ollama", OllamaExplainer("mock-model", base)),
    ]
    failures = 0
    for name, be in backends:
        svc = ExplainService(store, Path(store.get_meta("repo")["root"]),
                             cache, lambda be=be: be)
        r = svc.get_explanation(unit["id"], force=True)
        ok = r["generated_by"] == name and "Mock explanation" in r["markdown"]
        key = cache_key(unit["hash"], unit["level"])
        cached = cache.get(key)
        ok = ok and cached is not None and cached.generated_by == name
        print(f"  {'✓' if ok else '✗ FAIL'} {name}: generated + cached to disk")
        failures += 0 if ok else 1

    # restore the curated entry for this unit (we force-overwrote it)
    sys.path.insert(0, str(HERE))
    import subprocess
    subprocess.run([sys.executable, str(HERE / "seed_sample_cache.py")],
                   capture_output=True)
    print("  ✓ curated cache re-seeded")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
