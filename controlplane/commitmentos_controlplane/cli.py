"""Run the demo onboarding page: uv run onboard (http://127.0.0.1:8760)."""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="onboard", description="Onboard Ovenly on one click, for the demo")
    parser.add_argument("--port", type=int, default=8760)
    args = parser.parse_args(argv)

    import uvicorn

    from commitmentos_controlplane.app import build_app

    print(f"Onboarding page on http://127.0.0.1:{args.port}")
    print("It starts the MCP server (8765) and the console (8766) for you, so stop them in other terminals first.")
    print("Press Ctrl+C here to stop all three.")
    # Local only on purpose: the page writes .env and starts processes on this machine.
    uvicorn.run(build_app(), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
