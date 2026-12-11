from __future__ import annotations

from dataclasses import dataclass, asdict
from fastapi import APIRouter


@dataclass(frozen=True)
class ToolMetadata:
    id: str
    path: str
    name: str
    short_description: str
    icon: str
    category: str = "Excel"

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


class ToolRegistry:
    """Registry for modular tools so new tools can be plugged in easily."""

    def __init__(self) -> None:
        self._tools: list[tuple[ToolMetadata, APIRouter]] = []

    def register(self, metadata: ToolMetadata, router: APIRouter) -> None:
        self._tools.append((metadata, router))

    @property
    def tools(self) -> list[ToolMetadata]:
        return [meta for meta, _ in self._tools]

    @property
    def routers(self) -> list[APIRouter]:
        return [router for _, router in self._tools]


registry = ToolRegistry()
