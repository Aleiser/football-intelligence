"""Structural interface for legitimate match data providers."""
from __future__ import annotations
from typing import Any, Protocol


class MatchDataProvider(Protocol):
    def fixtures(self, date_yyyymmdd: str, timezone: str = "UTC") -> dict[str, Any]: ...
    def match_details(self, match_id: int | str) -> dict[str, Any]: ...
