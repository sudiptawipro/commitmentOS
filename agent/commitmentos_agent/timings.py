"""Where the time went in the newest runs: `uv run timings` (or `uv run timings -n 10`).

`uv run timings --steps` lists every step of the newest run: each model call with its model,
seconds and tokens, each tool call, and each slow or busy retry.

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
        "timed": any(e.get("kind") == "model_choice" and "ms" in e for e in events),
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
        if not r["timed"]:
            lines.append(f"{r['run']:24} {r['pane']:12} (from before step timing; left out of the sums)")
            continue
        lines.append(f"{r['run']:24} {r['pane']:12} {r['model_calls']:>11} {r['model_s']:>8.1f} "
                     f"{r['slowest_model_s']:>8.1f} {r['tool_calls']:>6} {r['tool_s']:>7.2f} {tokens:>20} "
                     f"{r['retries']:>7} {r['total_s']:>8.1f}{mark}")
    rows = [r for r in rows if r["timed"]]
    if not rows:
        lines.append("None of these runs has step timing yet. Run an agent again, then run this.")
        return "\n".join(lines)
    if len(rows) > 1:
        tot = {k: sum(r[k] for r in rows) for k in ("model_calls", "model_s", "tool_calls", "tool_s", "total_s")}
        lines.append("-" * len(head))
        lines.append(f"{'all':24} {'':12} {tot['model_calls']:>11} {tot['model_s']:>8.1f} {'':>8} "
                     f"{tot['tool_calls']:>6} {tot['tool_s']:>7.2f} {'':>20} {'':>7} {tot['total_s']:>8.1f}")
    model_s = sum(r["model_s"] for r in rows)
    total_s = sum(r["total_s"] for r in rows) or 1
    lines.append(f"Model share of the time: {100 * model_s / total_s:.0f}%.")
    return "\n".join(lines)


def steps(path: Path) -> str:
    """Every step of one run, in order, with how long it took."""
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    out = [f"Run {path.stem[4:]}"]
    t0 = datetime.fromisoformat(events[0]["t"]) if events else None
    for e in events:
        at = f"{(datetime.fromisoformat(e['t']) - t0).total_seconds():6.1f}s" if t0 else ""
        kind = e.get("kind")
        if kind == "model_choice":
            u = e.get("usage") or {}
            did = ", ".join(c["tool"] for c in e.get("tool_calls") or []) or "reply"
            out.append(f"{at}  model {e.get('model', '?'):24} {(e.get('ms') or 0) / 1000:5.1f} s  "
                       f"in {u.get('tokens_in', '-')}, out {u.get('tokens_out', '-')}, "
                       f"thinking {u.get('tokens_thinking', '-')}  -> {did}")
        elif kind == "tool_result":
            res = e.get("result") or {}
            code = (res.get("error") or {}).get("error_code") if res.get("ok") is False else "ok"
            out.append(f"{at}  tool  {e.get('tool', '?'):24} {(e.get('ms') or 0):5d} ms  {code}")
        elif kind in ("model_slow", "model_busy"):
            word = "slow, no answer" if kind == "model_slow" else "busy"
            out.append(f"{at}  {e.get('model', '?')} {word}; retry in {e.get('after_seconds')} s")
        elif kind == "model_fallback":
            out.append(f"{at}  switched to {e.get('model')}")
        elif kind == "final":
            t = e.get("timing") or {}
            out.append(f"{at}  done: {(t.get('total_ms') or 0) / 1000:.1f} s in all, "
                       f"model {(t.get('model_ms') or 0) / 1000:.1f} s")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="timings", description=__doc__.splitlines()[0])
    ap.add_argument("-n", type=int, default=5, help="how many of the newest runs (default 5)")
    ap.add_argument("--logs", default="logs", help="folder with run-*.jsonl (default logs)")
    ap.add_argument("--steps", action="store_true", help="every step of the newest run")
    args = ap.parse_args(argv)
    paths = sorted(Path(args.logs).glob("run-*.jsonl"))[-args.n:]
    if not paths:
        print(f"No runs in {args.logs}/ yet.")
        return
    if args.steps:
        print(steps(paths[-1]))
        return
    print(table([summarize(p) for p in paths]))


if __name__ == "__main__":
    main()
