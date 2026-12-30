"""Command line for the Ovenly demo: ovenly seed | reset | check."""

from __future__ import annotations

import argparse
import json
import sys

from dotenv import load_dotenv


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(prog="ovenly", description="Ovenly demo for CommitmentOS")
    parser.add_argument("--store", choices=["neo4j", "memory"], default=None,
                        help="defaults to COMMITMENTOS_STORE in .env")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed", help="add the demo data (safe to run twice)")
    rst = sub.add_parser("reset", help="wipe the shared memory: a blank slate over the company's records")
    rst.add_argument("--examples", action="store_true", help="also add the four example commitments")
    chk = sub.add_parser("check", help="print what is linked to a customer, order, invoice or ticket")
    chk.add_argument("subject", help="for example inv-881")
    srv = sub.add_parser("serve", help="run the MCP server on localhost:8765/mcp")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8765)
    con = sub.add_parser("connect", help="let Claude Desktop use the running server as one agent, over stdio")
    con.add_argument("--as", dest="agent", default="auditor",
                     choices=["auditor", "sales", "support", "billing", "install"])
    con.add_argument("--url", default=None, help="the server's MCP address; defaults to COMMITMENTOS_URL or "
                                                  "http://127.0.0.1:8765/mcp")
    con.add_argument("--print-config", action="store_true",
                     help="print the block for Claude Desktop's claude_desktop_config.json and stop")
    pin = sub.add_parser("pincode", help="check the pincode lookup answers from this machine")
    pin.add_argument("pincode", nargs="?", default="560034")
    web = sub.add_parser("search", help="check web search works from this machine (uses one search)")
    web.add_argument("query", nargs="?", default="food delivery market in Mysuru")
    args = parser.parse_args(argv)

    if args.cmd == "connect":
        import os

        from commitmentos_accounts.connect import DEFAULT_URL, run

        return run(args.agent, args.url or os.environ.get("COMMITMENTOS_URL") or DEFAULT_URL, args.print_config)

    if args.cmd in ("pincode", "search"):
        from commitmentos.errors import Refusal

        from commitmentos_accounts.pincode import PincodeClient
        from commitmentos_accounts.web_search import WebSearchClient

        try:
            found = (PincodeClient().lookup(args.pincode).as_dict() if args.cmd == "pincode"
                     else WebSearchClient().search(args.query))
        except Refusal as refusal:
            print(json.dumps(refusal.envelope(), indent=2))
            return 1
        print(json.dumps(found, indent=2, ensure_ascii=False))
        return 0

    from commitmentos.commitments import check
    from commitmentos.store import open_store

    from commitmentos_accounts.seed import reset, seed

    store = open_store(args.store)
    try:
        if args.cmd == "seed":
            seed(store)
            print("Seeded Ovenly and Nimbus Kitchens.")
        elif args.cmd == "reset":
            reset(store, examples=args.examples)
            print("Reset: the shared memory is blank" + (", with the four example items" if args.examples else "")
                  + "; the company's records and the install-area list are back to their start.")
        elif args.cmd == "serve":
            import uvicorn

            from commitmentos_accounts.app import build_server

            with store.transaction() as tx:
                agents = len(tx.find("Agent"))
            if agents == 0 and store.name == "memory":
                seed(store)
                agents = -1
            core = build_server(store)
            core.public_url = f"http://localhost:{args.port}"  # the links to the Prefab screens
            print(f"CommitmentOS on http://{args.host}:{args.port}/mcp  (store: {store.name})")
            if agents == -1:
                print("The in-memory store starts empty, so the demo seed was loaded. It is lost when the server stops.")
            elif agents == 0:
                print("Warning: the shared memory is empty. Run `uv run ovenly reset` in another terminal.")
            print("Agent console: run `uv run console`. The /mcp address is for MCP clients, not for a browser.")
            uvicorn.run(core.http_app(), host=args.host, port=args.port, log_level="warning")
        elif args.cmd == "check":
            with store.transaction() as tx:
                print(json.dumps(check(tx, args.subject), indent=2, ensure_ascii=False))
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
