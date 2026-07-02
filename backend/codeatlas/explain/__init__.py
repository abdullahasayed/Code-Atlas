"""Pluggable explanation layer. `get_explainer()` resolves the active backend
from config (env > codeatlas.toml > auto-detection > structural fallback)."""
from __future__ import annotations

from ..config import llm_config
from .base import Explainer, Explanation, ExplainerError, cache_key, PROMPT_VERSION
from .cache import DiskCache
from .llm import AnthropicExplainer, OllamaExplainer, OpenAICompatExplainer
from .structural import StructuralExplainer
from .service import ExplainService

__all__ = ["Explainer", "Explanation", "ExplainerError", "cache_key",
           "PROMPT_VERSION", "DiskCache", "ExplainService", "get_explainer",
           "StructuralExplainer", "AnthropicExplainer", "OpenAICompatExplainer",
           "OllamaExplainer", "backend_info"]

_structural = StructuralExplainer()


def get_explainer() -> Explainer:
    cfg = llm_config()
    b = cfg["backend"]
    try:
        if b == "anthropic" and cfg["anthropic_api_key"]:
            return AnthropicExplainer(cfg["anthropic_api_key"], cfg["anthropic_model"])
        if b == "openai":
            return OpenAICompatExplainer(cfg["openai_api_key"] or "",
                                         cfg["openai_model"], cfg["openai_base_url"])
        if b == "ollama":
            return OllamaExplainer(cfg["ollama_model"], cfg["ollama_base_url"])
    except Exception:
        pass
    return _structural


def backend_info() -> dict:
    cfg = llm_config()
    e = get_explainer()
    model = {"anthropic": cfg["anthropic_model"], "openai": cfg["openai_model"],
             "ollama": cfg["ollama_model"]}.get(e.name)
    return {"backend": e.name, "is_llm": e.is_llm, "model": model}
