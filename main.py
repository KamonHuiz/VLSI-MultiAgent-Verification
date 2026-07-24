"""Entry point / smoke check for the VLSI multi-agent verification system.

Run with:  uv run python main.py   (or:  uv run vlsi-verif)

This intentionally does not call any LLM — it just confirms the package and
configuration import cleanly, which is a useful first check after cloning.
"""

from __future__ import annotations

from vlsi_verif import __version__
from vlsi_verif.config import get_settings


def main() -> None:
    settings = get_settings()
    print(f"VLSI Multi-Agent Verification v{__version__}")
    print(f"  planner model : {settings.planner_model}")
    print(f"  fast model    : {settings.fast_model}")
    print(f"  specs dir     : {settings.specs_dir}")
    has_anthropic = "set" if settings.anthropic_api_key else "MISSING (see .env.example)"
    print(f"  ANTHROPIC_API_KEY: {has_anthropic}")


if __name__ == "__main__":
    main()
