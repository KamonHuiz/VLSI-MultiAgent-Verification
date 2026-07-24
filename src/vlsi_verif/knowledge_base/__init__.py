"""Project Knowledge Base — store & reuse successful projects.

Each signed-off project becomes a reusable, versioned asset: the approved plan,
distilled protocol knowledge (signals, transaction/timing rules, known corner
cases), the testcase list & coverage model, and debug lessons.

A new project derived from a known protocol loads the baseline, diffs the new
spec against it, processes only the delta, and merges into a new version
(e.g. ``AXI-Base`` -> ``AXI-NanoChip-v1``) rather than re-ingesting from scratch.

Combines a vector store (semantic retrieval) with a structured store
(JSON/graph — signal lists, rules, version metadata) for precise version diffs.

Implementation lands on ``features/knowledge-base``.
"""

__all__: list[str] = []
