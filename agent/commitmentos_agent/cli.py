"""Run the agent console: uv run console (http://127.0.0.1:8766)."""

from __future__ import annotations

import argparse
import sys

from dotenv import load_dotenv


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(prog="console", description="Agent console for the CommitmentOS demo")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--config", default=None, help="panes file; defaults to the built-in panes.json")
    args = parser.parse_args(argv)

    import uvicorn

    from commitmentos_agent.console import Console, load_config

    console = Console(load_config(args.config))
    print(f"Agent console on http://{args.host}:{args.port}  (MCP server: {console.server_url})")
    uvicorn.run(console.app(), host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
