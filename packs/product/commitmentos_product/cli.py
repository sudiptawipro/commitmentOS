"""Command line for Wayloom, the second demo customer: wayloom reset | serve."""

from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv

from commitmentos.store import GraphStore, open_store

DEFAULT_URI = "bolt://localhost:7688"
PORT = 8775


def open_own_store(kind: str | None = None) -> GraphStore:
    """Wayloom's own database. It never falls back to NEO4J_URI, which is Ovenly's."""
    kind = (kind or os.environ.get("COMMITMENTOS_STORE", "neo4j")).lower()
    if kind != "neo4j":
        return open_store(kind)
    from commitmentos.store.neo4j import Neo4jStore

    return Neo4jStore(uri=os.environ.get("WAYLOOM_NEO4J_URI") or DEFAULT_URI, user="neo4j",
                      password=os.environ.get("WAYLOOM_NEO4J_PASSWORD") or "wayloom-demo-pass")


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(prog="wayloom", description="Wayloom demo for CommitmentOS")
    parser.add_argument("--store", choices=["neo4j", "memory"], default=None, help="defaults to COMMITMENTOS_STORE in .env")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("reset", help="a blank shared memory over Wayloom's records; Ovenly's is another database")
    srv = sub.add_parser("serve", help=f"run Wayloom's MCP server on localhost:{PORT}/mcp")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args(argv)

    from commitmentos_product.seed import reset, seed

    store = open_own_store(args.store)
    try:
        if args.cmd == "reset":
            reset(store)
            print("Reset: Wayloom's shared memory is blank; its records are back to their start.")
            return 0
        import uvicorn

        from commitmentos_product.app import build_server

        if store.name == "memory":
            seed(store)
        core = build_server(store)
        core.public_url = f"http://localhost:{args.port}"
        print(f"Wayloom's CommitmentOS on http://{args.host}:{args.port}/mcp  (store: {store.name})")
        uvicorn.run(core.http_app(), host=args.host, port=args.port, log_level="warning")
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
