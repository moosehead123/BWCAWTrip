"""Shared test doubles (importable from test modules)."""

from __future__ import annotations

import json
import pathlib
from typing import Any

FIXTURES = pathlib.Path(__file__).parent / "fixtures"


class FakeClient:
    """Stand-in for WebClient that serves fixture files by URL substring.

    ``routes`` maps a URL substring to a fixture filename under tests/fixtures.
    JSON files return parsed JSON; other extensions return text.
    """

    def __init__(self, routes: dict[str, str]) -> None:
        self.routes = routes
        self.requested: list[str] = []

    def _resolve(self, url: str) -> pathlib.Path:
        self.requested.append(url)
        for pattern, filename in self.routes.items():
            if pattern in url:
                return FIXTURES / filename
        raise KeyError(f"no fake route matches {url!r}")

    def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        path = self._resolve(url)
        return json.loads(path.read_text())

    def get_text(self, url: str, params: dict[str, Any] | None = None) -> str:
        path = self._resolve(url)
        return path.read_text()

    def close(self) -> None:
        pass
