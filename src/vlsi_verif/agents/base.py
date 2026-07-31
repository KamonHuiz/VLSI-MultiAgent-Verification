"""Shared building blocks for the domain agents.

Provides LLM factories for both Anthropic (legacy) and Gemini (NanoChip v1.2),
plus the ``BaseAgent`` abstract contract that every pipeline node implements.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..config import get_settings


# ---------------------------------------------------------------------------
# LLM Factories
# ---------------------------------------------------------------------------

def llm(*, fast: bool = False, **kwargs: Any):
    """Return a configured LangChain Anthropic chat model (legacy).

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


def gemini_llm(*, pro: bool = False, **kwargs: Any):
    """Return a configured LangChain Gemini chat model (NanoChip v1.2 primary).

    Uses ``langchain-google-genai`` wrapper for LangGraph compatibility.
    Pass ``pro=True`` for the most capable Gemini Pro model; default is Flash.

    Supports structured output via ``.with_structured_output(PydanticModel)``.
    """
    from langchain_google_genai import ChatGoogleGenerativeAI

    settings = get_settings()
    model = settings.gemini_pro_model if pro else settings.gemini_model
    return ChatGoogleGenerativeAI(
        model=model,
        google_api_key=settings.gemini_api_key,
        **kwargs,
    )


def gemini_direct(*, model: str | None = None):
    """Return a raw ``google-genai`` GenerativeModel for non-agent tasks.

    Use this for simple extraction tasks (e.g., parsing a PDF table) where
    LangChain agent overhead is unnecessary.  Supports structured output via
    ``response_schema`` in ``generation_config``.
    """
    from google import genai

    settings = get_settings()
    client = genai.Client(api_key=settings.gemini_api_key)
    return client, model or settings.gemini_model


# ---------------------------------------------------------------------------
# Base Agent Contract
# ---------------------------------------------------------------------------

class BaseAgent(ABC):
    """Minimal agent contract: take the shared state, return an update to it.

    Every pipeline node (Nodes 1-13) implements this interface.  The
    ``run`` method receives the current ``NanoChipState`` dict and returns
    a partial update to be merged back into state by LangGraph.
    """

    name: str = "agent"

    @abstractmethod
    def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Execute this agent's step and return a partial state update."""
        raise NotImplementedError
