"""A tiny URL router: pattern registration and request dispatch.

Patterns use `{name}` placeholders — `/tasks/{id}` — which compile to named
regex groups. app.py registers handlers here and calls `dispatch` per request.
Deliberately dependency-free: ~80 lines instead of a web framework.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

# `{id}` → named group capturing everything up to the next slash.
_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def compile_path(path: str) -> re.Pattern:
    """Turn '/tasks/{id}/status' into a compiled regex with named groups."""
    pattern = _PLACEHOLDER.sub(lambda m: f"(?P<{m.group(1)}>[^/]+)", path)
    return re.compile(f"^{pattern}$")


@dataclass
class Route:
    """One registered (method, pattern) → handler binding."""

    method: str
    path: str
    pattern: re.Pattern
    handler: Callable

    def match(self, method: str, url_path: str) -> dict | None:
        """Params dict if this route matches, else None."""
        if method != self.method:
            return None
        m = self.pattern.match(url_path)
        return m.groupdict() if m else None


class Router:
    """Ordered route table; first match wins."""

    def __init__(self):
        self._routes: list[Route] = []

    def add(self, method: str, path: str, handler: Callable) -> None:
        """Register a handler, e.g. add('GET', '/tasks/{id}', get_task)."""
        route = Route(method=method.upper(), path=path,
                      pattern=compile_path(path), handler=handler)
        self._routes.append(route)

    def dispatch(self, method: str, url_path: str):
        """Find the first matching route.

        Returns (handler, params) on a hit; (None, {}) on a miss so the
        caller can turn it into a 404 without exception plumbing.
        """
        for route in self._routes:
            params = route.match(method.upper(), url_path)
            if params is not None:
                return route.handler, params
        return None, {}

    def allowed_methods(self, url_path: str) -> list[str]:
        """Methods that WOULD match this path — powers 405 responses."""
        methods = {r.method for r in self._routes
                   if r.pattern.match(url_path)}
        return sorted(methods)
