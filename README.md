# VLSI Multi-Agent Verification

> **NanoChip · AI Team · Digital Verification**

A **multi-agent AI system** that acts as a *verification planner*: it reads a
hardware spec and produces a structured, reviewable **verification plan**
(scope, testcases, coverage goals, assertion targets, debug hints, risks).
A human engineer approves the plan, then **Claude Code** implements the actual
RTL / UVM / SVA / testbench code from it.

The split is the core idea:

| Layer | Owner | Responsibility |
| --- | --- | --- |
| **Planning / Thinking** | Multi-agent system (LangChain + LangGraph) | analyse spec, propose testcases / coverage / assertions / debug ideas, package the plan |
| **Execution** | **Claude Code** | turn the approved plan into runnable code |
| **Knowledge** | Project Knowledge Base | store & reuse plans + protocol knowledge across projects |

See [docs/PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md) for the full architecture, goals, and rationale.

---

## Repository layout

```
.
├── src/vlsi_verif/          # the Python agent system
│   ├── config.py            # settings loaded from .env (pydantic-settings)
│   ├── schemas.py           # VerificationPlan & related data models
│   ├── agents/              # domain agents (spec analyzer, testcase proposer, ...)
│   ├── rag/                 # structure-aware spec ingestion + hybrid retrieval
│   ├── orchestrator/        # LangGraph state graph wiring the agents together
│   └── knowledge_base/      # versioned per-protocol knowledge store
├── hw/                      # hardware RTL + verification
│   ├── rtl/axi4_slave/      # AXI4 memory-mapped slave (see RTL_CONTEXT.md)
│   ├── tb/                  # testbenches (none yet — verification phase)
│   └── sim/                 # run.do, run.ps1 (Windows), Makefile (Linux/WSL)
├── data/
│   └── specs/               # spec PDFs (git-ignored — IP sensitive)
├── docs/PROJECT_OVERVIEW.md
├── plans/                   # generated verification plans (git-ignored outputs)
├── tests/                   # pytest smoke tests
├── main.py                  # entry point / import smoke check
├── pyproject.toml           # uv-managed project + dependencies
├── .env.example             # copy to .env and fill in
└── .gitignore
```

---

## Prerequisites

- **Python 3.12+** and **[uv](https://docs.astral.sh/uv/)** (the project is uv-managed).
- **QuestaSim / ModelSim** with a valid license — only needed for the hardware
  simulation demo, not for the agent system. This repo was validated against
  **QuestaSim 10.2c**.

---

## Quick start — agent system

```bash
# 1. Install dependencies (uv creates the venv and installs the package)
uv sync --extra dev

# 2. Configure secrets
cp .env.example .env        # then edit .env and add your API keys

# 3. Sanity check (no LLM call — just confirms config imports cleanly)
uv run python main.py       # or: uv run vlsi-verif

# 4. Run the tests
uv run pytest
```

`.env` holds your `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, and optional LangSmith
tracing keys — see [.env.example](.env.example) for every setting. It is
git-ignored; never commit real keys.

---

## Quick start — RTL compile check

The current hardware target is an **AXI4 full memory-mapped slave**
(`hw/rtl/axi4_slave/`) — bursts (INCR/WRAP/FIXED), narrow transfers, WSTRB,
skid buffers, SLVERR on out-of-range access. Design rationale, module
descriptions, and scope are documented in
[hw/rtl/axi4_slave/RTL_CONTEXT.md](hw/rtl/axi4_slave/RTL_CONTEXT.md).

There is no testbench yet (that's the next phase), so the sim scripts run a
**compile + elaborate** smoke test only.

**Windows (PowerShell):**

```powershell
# Resolves QuestaSim from $env:QUESTA_HOME, PATH, or a known install path.
powershell -ExecutionPolicy Bypass -File hw\sim\run.ps1
```

**Linux / WSL (with `vsim` on PATH):**

```bash
cd hw/sim && make lint
```

Expected: all 7 RTL files compile and `axi4_slave_top` elaborates with no
errors.

If you see `Unable to checkout a license`, set the FlexLM license variable
(`LM_LICENSE_FILE`) — see [.env.example](.env.example). `run.ps1` auto-detects a
`LICENSE.dat` next to `vsim.exe` if the variable is unset.

---

## Branching model

- `main` — stable, reviewed integration branch (protected; merge via PR).
- `develop` — day-to-day integration.
- `features/rag` — spec ingestion & retrieval pipeline.
- `features/agents` — domain agents + LangGraph orchestrator.
- `features/knowledge-base` — versioned project knowledge base.
- `features/verification` — RTL + testbench + Claude Code execution workflow.

Work on a `features/*` branch → PR into `develop` → periodically merge `develop`
into `main`.

---

## Notes on specs & IP

Spec PDFs live in `data/specs/` and are **git-ignored** — internal specs and
specs derived from commercial standards are IP-sensitive and must not be pushed.
See [data/specs/README.md](data/specs/README.md). The public **AMBA AXI
(ARM IHI0022C)** spec is used for development; download it into that folder.
