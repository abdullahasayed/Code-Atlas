"""Configuration: paths, limits, and LLM backend selection.

Everything works with zero configuration (offline structural explainer +
shipped cache). Env vars / codeatlas.toml unlock live LLM backends:

  CODEATLAS_BACKEND     auto | anthropic | openai | ollama | structural
  ANTHROPIC_API_KEY     enables the anthropic backend (auto-detected)
  ANTHROPIC_MODEL       default: claude-sonnet-4-5
  OPENAI_API_KEY        enables the openai-compatible backend (auto-detected)
  OPENAI_BASE_URL       default: https://api.openai.com/v1  (point at vLLM/Together/etc.)
  OPENAI_MODEL          default: gpt-4o-mini
  OLLAMA_BASE_URL       default: http://localhost:11434
  OLLAMA_MODEL          default: qwen2.5-coder:7b
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

try:  # tomllib is stdlib on 3.11+; degrade gracefully on 3.10
    import tomllib  # type: ignore
except ImportError:  # pragma: no cover
    tomllib = None

# ---------------------------------------------------------------- paths
# Repo root = two levels above this file (backend/codeatlas/config.py)
ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = Path(os.environ.get("CODEATLAS_DATA", ROOT / "data"))
INDEX_DIR = DATA_DIR / "index"
CACHE_DIR = DATA_DIR / "cache"
CLONE_DIR = DATA_DIR / "repos"
SAMPLE_REPO = ROOT / "sample_repo" / "orbit"
SELF_REPO = ROOT / "backend"
FRONTEND_DIST = ROOT / "frontend" / "dist"

for d in (INDEX_DIR, CACHE_DIR, CLONE_DIR):
    d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- ingestion limits
MAX_FILE_BYTES = 1_000_000          # skip files larger than this
MAX_FILES = 30_000                  # hard cap per repo (guard rail)
MAX_MINIFIED_AVG_LINE = 300         # avg line length above this => treat as generated
BLOCK_MIN_FN_LINES = 8              # functions shorter than this get no L0 blocks
BLOCK_MAX_FN_LINES = 400            # functions longer than this get no L0 blocks
MAX_BLOCKS_PER_FN = 15

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "bower_components", "vendor",
    "third_party", "thirdparty", "dist", "build", "out", "_build", "target",
    "venv", ".venv", "env", ".env.d", "__pycache__", ".mypy_cache",
    ".pytest_cache", ".ruff_cache", ".tox", "eggs", ".eggs", "site-packages",
    ".next", ".nuxt", ".output", "coverage", ".coverage_html", ".idea",
    ".vscode", ".gradle", ".cargo", "Pods", "DerivedData", ".terraform",
    ".serverless", ".parcel-cache", ".turbo", ".yarn", ".pnpm-store",
    ".codeatlas", "htmlcov",
}
SKIP_FILE_SUFFIXES = (
    ".min.js", ".min.css", ".map", ".lock", ".sum", ".snap",
    "-lock.json", ".lock.json",
)
SKIP_FILE_NAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
    "Cargo.lock", "go.sum", "composer.lock", "Gemfile.lock",
}

# ---------------------------------------------------------------- LLM config
def _toml() -> dict:
    p = ROOT / "codeatlas.toml"
    if tomllib and p.exists():
        try:
            return tomllib.loads(p.read_text())
        except Exception as e:  # malformed config should not kill the app
            print(f"[codeatlas] WARNING: could not parse codeatlas.toml: {e}", file=sys.stderr)
    return {}


def llm_config() -> dict:
    """Resolve LLM settings from env > codeatlas.toml > defaults."""
    t = _toml().get("llm", {})

    def pick(env: str, key: str, default: str | None = None):
        return os.environ.get(env) or t.get(key) or default

    backend = (pick("CODEATLAS_BACKEND", "backend", "auto") or "auto").lower()
    cfg = {
        "backend": backend,
        "anthropic_api_key": pick("ANTHROPIC_API_KEY", "anthropic_api_key"),
        "anthropic_model": pick("ANTHROPIC_MODEL", "anthropic_model", "claude-sonnet-4-5"),
        "openai_api_key": pick("OPENAI_API_KEY", "openai_api_key"),
        "openai_base_url": pick("OPENAI_BASE_URL", "openai_base_url", "https://api.openai.com/v1"),
        "openai_model": pick("OPENAI_MODEL", "openai_model", "gpt-4o-mini"),
        "ollama_base_url": pick("OLLAMA_BASE_URL", "ollama_base_url", "http://localhost:11434"),
        "ollama_model": pick("OLLAMA_MODEL", "ollama_model", "qwen2.5-coder:7b"),
    }
    if backend == "auto":
        if cfg["anthropic_api_key"]:
            cfg["backend"] = "anthropic"
        elif cfg["openai_api_key"]:
            cfg["backend"] = "openai"
        else:
            cfg["backend"] = "structural"
    return cfg
