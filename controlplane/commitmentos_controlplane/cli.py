"""Run the CommitmentOS side of the demo: uv run onboard (http://127.0.0.1:8760)."""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="onboard", description="CommitmentOS: add Ovenly as a customer, on one click")
    parser.add_argument("--port", type=int, default=8760)
    args = parser.parse_args(argv)

    import uvicorn

    from commitmentos_controlplane.app import build_app
    from commitmentos_controlplane.onboard import Launcher, Onboarding

    print(f"CommitmentOS on http://127.0.0.1:{args.port}")
    print("It starts the MCP server (8765) and Ovenly's portal (8766) for you, so stop them in other terminals first.")
    print("Press Ctrl+C here to stop all three.")
    # Local only on purpose: the page writes .env and starts processes on this machine.
    launcher = Launcher(control_url=f"http://127.0.0.1:{args.port}")
    uvicorn.run(build_app(Onboarding(launcher=launcher)), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
