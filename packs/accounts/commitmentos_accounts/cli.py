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
    sub.add_parser("reset", help="wipe the shared memory and put the demo back to its start")
    chk = sub.add_parser("check", help="print what is linked to a customer, order, invoice or ticket")
    chk.add_argument("subject", help="for example inv-881")
    args = parser.parse_args(argv)

    from commitmentos.commitments import check
    from commitmentos.store import open_store

    from commitmentos_accounts.seed import reset, seed

    store = open_store(args.store)
    try:
        if args.cmd == "seed":
            seed(store)
            print("Seeded Ovenly and Nimbus Kitchens.")
        elif args.cmd == "reset":
            reset(store)
            print("Reset: shared memory and install-area list are back to the demo start.")
        elif args.cmd == "check":
            with store.transaction() as tx:
                print(json.dumps(check(tx, args.subject), indent=2, ensure_ascii=False))
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
