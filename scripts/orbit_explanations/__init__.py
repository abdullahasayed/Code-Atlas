"""Curated explanations for the bundled Orbit sample repo.

Written at build time by Claude Fable 5 acting as the LLM backend
("Fable is its own LLM"). Link syntax [[q:<qname>|label]] is resolved to
real unit ids by scripts/seed_sample_cache.py, which writes the entries into
the standard disk cache — the exact cache live backends read and write.
"""
from .part_core import EXPLANATIONS as CORE
from .part_server import EXPLANATIONS as SERVER
from .part_web import EXPLANATIONS as WEB

EXPLANATIONS: dict[str, str] = {}
for part in (CORE, SERVER, WEB):
    EXPLANATIONS.update(part)
