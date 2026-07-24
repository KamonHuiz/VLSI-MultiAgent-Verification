"""Shared building blocks for the domain agents."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..config import get_settings


def llm(*, fast: bool = False, **kwargs: Any):
    """Return a configured LangChain chat model.

    Defaults to the Anthropic planner model; pass ``fast=True`` for cheap
    sub-tasks. Imported lazily so the package imports without the heavy
    LangChain deps installed.
    """
    from langchain_anthropic import ChatAnthropic

    settings = get_settings()
    model = settings.fast_model if fast else settings.planner_model
    return ChatAnthropic(
        model=model,
        api_key=settings.anthropic_api_key,
        **kwargs,
    )


class BaseAgent(ABC):
    """Minimal agent contract: take the shared state, return an update to it."""

    name: str = "agent"

    @abstractmethod
    def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Execute this agent's step and return a partial state update."""
        raise NotImplementedError
