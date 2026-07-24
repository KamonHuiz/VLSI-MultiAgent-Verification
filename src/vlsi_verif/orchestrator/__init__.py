"""LangGraph orchestration: a state graph wiring the domain agents together.

Modelled as a state graph with conditional edges and a human-in-the-loop
checkpoint (the engineer reviews/approves the plan before hand-off to Claude
Code). Lets a single node retry/resume on failure instead of re-running the
whole pipeline.

See ``graph`` for the graph builder. Implementation lands on ``features/agents``.
"""

__all__: list[str] = []
