"""Plays the demo week on the online copy, with the real model, and checks every beat.

    uv run python hosting/play_week.py https://commitmentos-kappa.vercel.app --out /tmp/week.json --empty

It empties the online memory first ("Set up Ovenly"), so it runs only with --empty. Heads approve with their
own tokens, read from .env.hosted. VERCEL_BYPASS, if set, is sent to get past Vercel's login. No secret is
printed or written to the report."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from dotenv import dotenv_values

from commitmentos_agent.console import load_config
from commitmentos_agent.demo import approval_decided, met

HEADS = {"sales-head": "SALES_HEAD_TOKEN", "support-head": "SUPPORT_HEAD_TOKEN",
         "finance-head": "FINANCE_HEAD_TOKEN", "install-lead": "INSTALL_LEAD_TOKEN"}
MEMORY = "/api/memory?subject=cust-nimbus"


class Site:
    def __init__(self, url: str) -> None:
        bypass = os.environ.get("VERCEL_BYPASS")
        self.http = httpx.Client(base_url=url, timeout=295,
                                 headers={"x-vercel-protection-bypass": bypass} if bypass else {})

    def get(self, path: str) -> Any:
        return self.http.get(path).raise_for_status().json()

    def post(self, path: str, body: Any = None, **kw: Any) -> Any:
        resp = self.http.post(path, json=body, **kw)
        out = resp.json()
        if resp.status_code >= 400:
            raise RuntimeError(f"{path} answered {resp.status_code}: {out.get('message')}")
        return out

    def run(self, path: str, body: Any = None) -> tuple[dict[str, Any], float]:
        """Send a message, wait for the reply, and return the run as the portal shows it."""
        began = time.monotonic()
        key = self.post(path, body)["run"]
        took = round(time.monotonic() - began, 1)
        state = self.get("/api/state")
        return next(r for r in [*state["runs"], state["alone"]] if r and r["key"] == key), took

    def decide(self, ask: dict[str, Any], tokens: dict[str, str | None]) -> dict[str, Any]:
        waiting = [a for a in self.get(MEMORY)["approvals"] if a["status"] == "pending" and a["approver"] == ask["approver"]]
        if not waiting:
            raise RuntimeError(f"nothing waits on the {ask['head']}")
        self.http.get(f"/answer/approval/{waiting[0]['id']}").raise_for_status()
        self.post("/approvals/sign-in", {"token": tokens[HEADS[ask["approver"]]]})
        self.post(f"/approvals/{waiting[0]['id']}/decide", {"decision": ask["decide"]})
        self.http.cookies.delete("cos_approver")
        return self.get(MEMORY)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url")
    ap.add_argument("--out", required=True, help="where to write the report")
    ap.add_argument("--empty", action="store_true", help="yes, empty the online memory first")
    ap.add_argument("--gap", type=float, default=30, help="seconds between messages (the free key has a per-minute limit)")
    args = ap.parse_args()
    if not args.empty:
        ap.error("this empties the online memory; add --empty to agree")
    tokens = dotenv_values(Path(__file__).resolve().parents[1] / ".env.hosted")
    config, site = load_config(), Site(args.url)
    report: dict[str, Any] = {"steps": []}

    def note(name: str, ok: bool, **more: Any) -> None:
        report["steps"].append({"step": name, "ok": ok, **more})
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(("ok    " if ok else "FAILED"), name, more.get("took", ""), "; ".join(more.get("missed", [])), more.get("error") or "", flush=True)

    def said(run: dict[str, Any], took: float) -> dict[str, Any]:
        used = [e["tool"] for e in run["events"] if e.get("kind") == "tool_call"]
        return {"pane": run["pane"], "took": took, "reply": run["reply"], "error": run["error"], "tools": used,
                "retries": sum(e.get("kind") in ("model_busy", "model_slow", "retry") for e in run["events"])}

    site.post("/setup/onboard")
    rows = site.get("/setup/check")["rows"]
    note("Set up Ovenly", all(r["ok"] for r in rows), agents=[r["agent"] for r in rows if r["ok"]])

    run, took = site.run("/api/without-memory")
    sent = [e["result"]["invoice"] for e in run["events"] if e.get("kind") == "tool_result"
            and e["tool"] == "invoice_send" and e["result"].get("ok")]
    charged = any(line["item"] == config["without_memory"]["item"] for i in sent for line in i["sent_lines"])
    note("Without memory: the promised installation is charged", charged, runs=[said(run, took)], took=took, error=run["error"])

    beats = [{"title": "Opening", **config["opening"]}, *config["beats"]]
    for n, beat in enumerate(beats):
        name, runs, talk = f"Beat {n}: {beat['title']}" if n else "Opening", {}, []
        try:
            for message in beat["runs"]:
                time.sleep(args.gap)
                run, took = site.run("/api/run", {"pane": message["pane"], "message": message["message"]})
                runs.setdefault(message["pane"], []).extend(run["events"])
                talk.append(said(run, took))
            memory = site.get(MEMORY)
            missed = [e["says"] for e in beat["expect"] if not met(e, runs, memory)]
            if ask := beat.get("approval"):
                if not approval_decided(ask, site.decide(ask, tokens)):
                    missed.append(ask["says"])
            errors = [t["error"] for t in talk if t["error"]]
            note(name, not missed and not errors, missed=missed, runs=talk, took=[t["took"] for t in talk], error="; ".join(errors))
        except (RuntimeError, httpx.HTTPError, StopIteration) as exc:
            note(name, False, runs=talk, error=f"{type(exc).__name__}: {exc}")

    site.post("/api/joiner")
    calls = site.get("/api/agents")["joiner"]["joined"] and site.post("/api/joiner/first-calls")["calls"]
    note("The Warranty agent joins", bool(calls) and [c["result"]["ok"] for c in calls] == [True, True, False])
    source = [e["result"].get("source") for r in site.get("/api/state")["runs"] for e in r["events"]
              if e.get("kind") == "tool_result" and e["tool"] == "pincode_lookup"]
    note("The pincode came from India Post, live", "india_post" in source, sources=source)
    return 0 if all(s["ok"] for s in report["steps"]) else 1


if __name__ == "__main__":
    sys.exit(main())
