"""Domain agents for the planning layer.

Each agent owns one slice of verification thinking and is intentionally small,
with its own prompt/tools/context so it can be evaluated in isolation:

    - SpecAnalyzerAgent    ingest spec, answer questions, extract signal/timing rules
    - TestcaseProposerAgent propose verification scenarios / testcases from the spec
    - CoverageAnalystAgent  read a coverage report, find holes, propose closing tests
    - AssertionPlannerAgent identify SVA targets from protocol/timing rules (intent only)
    - DebugAdvisorAgent     read logs/waveforms, suggest fail root-cause directions
    - PlanPackagerAgent     assemble everything into a VerificationPlan

Implementations live on the ``features/agents`` branch — the classes below are
lightweight stubs so the package structure is clear on ``main``.
"""

from .base import BaseAgent, llm

__all__ = ["BaseAgent", "llm"]
