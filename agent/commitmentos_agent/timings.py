"""Where the time went in the newest runs: `uv run timings` (or `uv run timings -n 10`).

Reads logs/run-*.jsonl. For each run: how many model calls and how long they took,
how many tool calls and how long they took, tokens, retries, and the total.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any


def summarize(path: Path) -> dict[str, Any]:
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    first = events[0] if events else {}
    out: dict[str, Any] = {
        "run": first.get("run", path.stem), "pane": first.get("pane", "?"), "model": first.get("model", "?"),
        "model_calls": 0, "model_s": 0.0, "tool_calls": 0, "tool_s": 0.0, "slowest_model_s": 0.0,
        "tokens_in": 0, "tokens_out": 0, "tokens_thinking": 0, "retries": 0, "finished": False, "total_s": 0.0,
    }
    for e in events:
        kind = e.get("kind")
        if kind == "model_choice":
            out["model_calls"] += 1
            sec = (e.get("ms") or 0) / 1000
            out["model_s"] += sec
            out["slowest_model_s"] = max(out["slowest_model_s"], sec)
            for k, v in (e.get("usage") or {}).items():
                out[k] = out.get(k, 0) + v
        elif kind == "tool_result":
            out["tool_calls"] += 1
            out["tool_s"] += (e.get("ms") or 0) / 1000
        elif kind in ("model_busy", "model_slow", "retry"):
            out["retries"] += 1
        elif kind == "final":
            out["finished"] = True
            total = (e.get("timing") or {}).get("total_ms")
            if total is not None:
                out["total_s"] = total / 1000
    if not out["total_s"] and len(events) > 1:
        t0, t1 = (datetime.fromisoformat(events[i]["t"]) for i in (0, -1))
        out["total_s"] = (t1 - t0).total_seconds()
    return out


def table(rows: list[dict[str, Any]]) -> str:
    head = f"{'run':24} {'pane':12} {'model calls':>11} {'model s':>8} {'slowest':>8} {'tools':>6} {'tool s':>7} " \
           f"{'tokens in/out/think':>20} {'retries':>7} {'total s':>8}"
    lines = [head, "-" * len(head)]
    for r in rows:
        tokens = f"{r['tokens_in']}/{r['tokens_out']}/{r['tokens_thinking']}"
        mark = "" if r["finished"] else "  (did not finish)"
        lines.append(f"{r['run']:24} {r['pane']:12} {r['model_calls']:>11} {r['model_s']:>8.1f} "
                     f"{r['slowest_model_s']:>8.1f} {r['tool_calls']:>6} {r['tool_s']:>7.2f} {tokens:>20} "
                     f"{r['retries']:>7} {r['total_s']:>8.1f}{mark}")
    if len(rows) > 1:
        tot = {k: sum(r[k] for r in rows) for k in ("model_calls", "model_s", "tool_calls", "tool_s", "total_s")}
        lines.append("-" * len(head))
        lines.append(f"{'all':24} {'':12} {tot['model_calls']:>11} {tot['model_s']:>8.1f} {'':>8} "
                     f"{tot['tool_calls']:>6} {tot['tool_s']:>7.2f} {'':>20} {'':>7} {tot['total_s']:>8.1f}")
    model_s = sum(r["model_s"] for r in rows)
    total_s = sum(r["total_s"] for r in rows) or 1
    lines.append(f"Model share of the time: {100 * model_s / total_s:.0f}%.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="timings", description=__doc__.splitlines()[0])
    ap.add_argument("-n", type=int, default=5, help="how many of the newest runs (default 5)")
    ap.add_argument("--logs", default="logs", help="folder with run-*.jsonl (default logs)")
    args = ap.parse_args(argv)
    paths = sorted(Path(args.logs).glob("run-*.jsonl"))[-args.n:]
    if not paths:
        print(f"No runs in {args.logs}/ yet.")
        return
    print(table([summarize(p) for p in paths]))


if __name__ == "__main__":
    main()
