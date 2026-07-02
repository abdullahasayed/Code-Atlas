"""Live LLM backends: Anthropic, OpenAI-compatible (any base_url: OpenAI,
Together, vLLM, LM Studio…), and Ollama. All share one prompt builder and
return the same Explanation type; the service layer handles caching and
fallback to the structural explainer on error.
"""
from __future__ import annotations

import json

import httpx

from .base import Explainer, Explanation, ExplainerError, LEVEL_NAMES

SYSTEM_PROMPT = """You are CodeAtlas, an expert code explainer inside a codebase \
visualizer. You write explanations that work for two readers at once: a first-semester \
CS student (clear, jargon explained on first use) and a staff engineer (precise, \
non-obvious observations, zero filler).

Rules:
- Explain what the code is FOR, not just what it literally does. Name the role it \
plays in the larger system.
- Never restate code line-by-line; surface intent, contracts, side effects, and gotchas.
- 60-180 words for blocks/functions; up to 250 for files/modules/system.
- Use markdown. Start with a one-sentence essence, then details.
- Cross-reference related units using EXACTLY this syntax: [[unit_id|label]] — only \
with unit_ids listed in the CONTEXT section. Cross-link callers, callees, and \
collaborators wherever natural.
- If context includes child summaries, synthesize them (bottom-up grounding); do not \
contradict them."""


def build_user_prompt(unit: dict, context: dict, level: int) -> str:
    parts = [f"LEVEL: L{level} ({LEVEL_NAMES[level]})",
             f"UNIT: {unit['kind']} `{unit['name']}` — qname `{unit['qname']}`"]
    if unit.get("lang"):
        parts.append(f"LANGUAGE: {unit['lang']}")
    ctxlines = []
    if context.get("parent"):
        p = context["parent"]
        ctxlines.append(f"parent: [[{p['id']}|{p['name']}]] ({p['kind']})")
    for key, label in (("callers", "called by"), ("callees", "calls"),
                       ("imports", "imports"), ("imported_by", "imported by"),
                       ("inherits", "inherits"), ("inherited_by", "subclassed by")):
        items = context.get(key) or []
        if items:
            ctxlines.append(label + ": " +
                            ", ".join(f"[[{i['id']}|{i['name']}]]" for i in items[:10]))
    if context.get("externals"):
        ctxlines.append("external deps: " + ", ".join(context["externals"][:10]))
    if ctxlines:
        parts.append("CONTEXT (usable cross-link ids):\n" + "\n".join(ctxlines))
    child_sums = context.get("child_summaries") or []
    if child_sums:
        parts.append("CHILD SUMMARIES (ground your synthesis in these):\n" +
                     "\n".join(f"- [[{cid}|{nm}]]: {s}" for cid, nm, s in child_sums[:25]))
    code = context.get("code")
    if code:
        if len(code) > 7000:
            code = code[:7000] + "\n… (truncated)"
        parts.append(f"CODE:\n```{unit.get('lang') or ''}\n{code}\n```")
    parts.append("Write the explanation now (markdown only, no preamble).")
    return "\n\n".join(parts)


class _HttpExplainer(Explainer):
    is_llm = True
    timeout = 90.0

    def _post(self, url: str, headers: dict, payload: dict) -> dict:
        try:
            try:
                r = httpx.post(url, headers=headers, json=payload,
                               timeout=self.timeout)
            except ImportError:
                # env demands a proxy scheme httpx can't provide (e.g. SOCKS
                # without socksio); retry ignoring proxy env rather than dying
                with httpx.Client(trust_env=False, timeout=self.timeout) as c:
                    r = c.post(url, headers=headers, json=payload)
        except httpx.HTTPError as e:
            raise ExplainerError(f"{self.name}: network error — {e}") from e
        if r.status_code >= 400:
            raise ExplainerError(f"{self.name}: HTTP {r.status_code} — {r.text[:300]}")
        try:
            return r.json()
        except json.JSONDecodeError as e:
            raise ExplainerError(f"{self.name}: non-JSON response") from e


class AnthropicExplainer(_HttpExplainer):
    name = "anthropic"

    def __init__(self, api_key: str, model: str,
                 base_url: str = "https://api.anthropic.com"):
        self.api_key, self.model, self.base_url = api_key, model, base_url.rstrip("/")

    def explain(self, unit, context, level) -> Explanation:
        data = self._post(
            f"{self.base_url}/v1/messages",
            {"x-api-key": self.api_key, "anthropic-version": "2023-06-01",
             "content-type": "application/json"},
            {"model": self.model, "max_tokens": 1024, "system": SYSTEM_PROMPT,
             "messages": [{"role": "user",
                           "content": build_user_prompt(unit, context, level)}]})
        try:
            text = "".join(b.get("text", "") for b in data["content"])
        except (KeyError, TypeError) as e:
            raise ExplainerError(f"anthropic: unexpected response shape") from e
        return Explanation(markdown=text.strip(), generated_by="anthropic",
                           model=self.model, level=level, unit_qname=unit["qname"])


class OpenAICompatExplainer(_HttpExplainer):
    name = "openai"

    def __init__(self, api_key: str, model: str, base_url: str):
        self.api_key, self.model, self.base_url = api_key, model, base_url.rstrip("/")

    def explain(self, unit, context, level) -> Explanation:
        headers = {"content-type": "application/json"}
        if self.api_key:
            headers["authorization"] = f"Bearer {self.api_key}"
        data = self._post(
            f"{self.base_url}/chat/completions", headers,
            {"model": self.model,
             "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                          {"role": "user",
                           "content": build_user_prompt(unit, context, level)}],
             "max_tokens": 1024})
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise ExplainerError("openai: unexpected response shape") from e
        return Explanation(markdown=(text or "").strip(), generated_by="openai",
                           model=self.model, level=level, unit_qname=unit["qname"])


class OllamaExplainer(_HttpExplainer):
    name = "ollama"
    timeout = 300.0   # local models can be slow

    def __init__(self, model: str, base_url: str = "http://localhost:11434"):
        self.model, self.base_url = model, base_url.rstrip("/")

    def explain(self, unit, context, level) -> Explanation:
        data = self._post(
            f"{self.base_url}/api/chat", {"content-type": "application/json"},
            {"model": self.model, "stream": False,
             "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                          {"role": "user",
                           "content": build_user_prompt(unit, context, level)}]})
        try:
            text = data["message"]["content"]
        except (KeyError, TypeError) as e:
            raise ExplainerError("ollama: unexpected response shape") from e
        return Explanation(markdown=(text or "").strip(), generated_by="ollama",
                           model=self.model, level=level, unit_qname=unit["qname"])
