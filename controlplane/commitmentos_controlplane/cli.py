"""Run the CommitmentOS side of the demo: uv run onboard (http://127.0.0.1:8760)."""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="onboard", description="CommitmentOS: add a customer, on one click")
    parser.add_argument("--port", type=int, default=8760)
    args = parser.parse_args(argv)

    import uvicorn

    from commitmentos_controlplane.app import build_app
    from commitmentos_controlplane.onboard import OVENLY, Launcher, Onboarding
    from commitmentos_controlplane.wayloom import WAYLOOM

    print(f"CommitmentOS on http://127.0.0.1:{args.port}")
    print("It starts each customer's MCP server and portal for you: 8765 and 8766 for Ovenly, 8775 and 8776 for Wayloom.")
    print("Stop them in other terminals first. Press Ctrl+C here to stop everything.")
    # Local only on purpose: the page writes .env and starts processes on this machine.
    url = f"http://127.0.0.1:{args.port}"
    customers = [Onboarding(customer=c, launcher=Launcher(control_url=url, customer=c)) for c in (OVENLY, WAYLOOM)]
    uvicorn.run(build_app(*customers), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
