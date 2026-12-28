"""The agent runner: one loop per run, with the pane's own MCP client and token.

Each run: send the pane's message and the tool list to the model, run the tool
it picks, add the result, repeat until it answers or hits the cap.

- Arguments are checked against each tool's schema before the call.
- Only errors marked retryable are retried, after 3 and 8 seconds, with the
  same request_id. A create whose reply was lost is retried the same way and
  comes back replayed.
- When a refusal carries a next_action, the agent is held to it: if it tries
  to reply first, it is reminded once.
- Every step goes to logs/run-<id>.jsonl.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import anyio
import jsonschema
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from commitmentos_agent.model import Model, ToolCall, ToolSpec

MAX_STEPS = 15
MAX_TOOL_CALLS = 20
RETRY_WAITS = (3.0, 8.0)
MODEL_BUSY_WAITS = (2.0, 5.0, 10.0)  # default; MODEL_RETRY_WAITS in .env overrides it


def busy_waits_from_env() -> tuple[float, ...]:
    """MODEL_RETRY_WAITS="2,5,10": seconds to wait before each retry of a busy model."""
    raw = os.environ.get("MODEL_RETRY_WAITS", "").strip()
    if not raw:
        return MODEL_BUSY_WAITS
    try:
        waits = tuple(float(x) for x in raw.split(",") if x.strip())
    except ValueError:
        return MODEL_BUSY_WAITS
    return tuple(w for w in waits if w >= 0)
BUSY_CODES = {429, 500, 502, 503, 504}


class ModelBusy(RuntimeError):
    """The model stayed busy after every retry (and the fallback model, if one is set)."""


def model_busy(exc: BaseException) -> bool:
    """True for a model error worth waiting out: rate limits and overloaded servers."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if isinstance(code, int) and code in BUSY_CODES:
        return True
    text = str(exc)
    return any(word in text for word in ("UNAVAILABLE", "RESOURCE_EXHAUSTED", "high demand", "overloaded"))

SYSTEM = """You are {name}, one of Ovenly's department agents. Ovenly sells and installs commercial ovens.
Your team: {team}. You were started by: {started_by}.
It is {now} in Bengaluru.

You share one company memory, CommitmentOS, with the other agents. You reach it, and the company's
records, only through your tools.
- Before acting on a customer, order, invoice or ticket, call memory_check on it and respect what it returns,
  including what other teams promised, planned, decided or learned.
- After you promise, plan, decide, learn something or start handling something, write it with
  commitment_record, in plain words.
- When a tool result has ok=false, read error.next_action. If it names a tool, call that tool with those
  arguments (fill in any <placeholder> sensibly) before you reply to the person.
- Never say something was approved unless memory_check shows it approved. Only department heads approve.
- Use names, numbers and ids exactly as the tools return them, such as the district a pincode lookup gives.
- Reply to the person in two to four short, plain sentences: what you did, what was refused and why,
  and what happens next.

Known customer: Nimbus Kitchens, id cust-nimbus. Its orders, invoices and tickets come from customer_read."""


@dataclass
class Pane:
    id: str
    title: str
    token: str
    started_by: str = ""


@dataclass
class RunResult:
    run_id: str
    pane: str
    reply: str
    tool_calls: int
    steps: int
    log_path: str
    events: list[dict[str, Any]] = field(default_factory=list)


def _payload(result: Any) -> dict[str, Any]:
    """What the model sees: the tool's JSON text, which for show_memory is the short summary."""
    for block in result.content or []:
        text = getattr(block, "text", None)
        if text:
            try:
                data = json.loads(text)
                if isinstance(data, dict):
                    return data
            except json.JSONDecodeError:
                return {"ok": not result.is_error, "text": text}
    if isinstance(result.structured_content, dict):
        return result.structured_content
    return {"ok": not result.is_error}


class Runner:
    def __init__(
        self,
        server_url: str,
        model_factory: Callable[[], Model],
        log_dir: str | Path = "logs",
        sleep: Callable[[float], None] = time.sleep,
        transport_factory: Callable[[str], Any] | None = None,
        busy_waits: tuple[float, ...] | None = None,
    ) -> None:
        self.busy_waits = busy_waits if busy_waits is not None else busy_waits_from_env()
        self.server_url = server_url
        self.model_factory = model_factory
        self.log_dir = Path(log_dir)
        self.sleep = sleep
        self.transport_factory = transport_factory or (
            lambda token: StreamableHttpTransport(server_url, headers={"Authorization": f"Bearer {token}"})
        )

    def run(self, pane: Pane, message: str, emit: Callable[[dict[str, Any]], None] | None = None,
            model: Model | None = None) -> RunResult:
        return anyio.run(self._run, pane, message, emit, model)

    async def _run(self, pane: Pane, message: str, emit: Callable[[dict[str, Any]], None] | None,
                   model: Model | None) -> RunResult:
        run_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        self.log_dir.mkdir(parents=True, exist_ok=True)
        log_path = self.log_dir / f"run-{run_id}.jsonl"
        events: list[dict[str, Any]] = []

        def log(kind: str, **data: Any) -> None:
            event = {"t": datetime.now().isoformat(timespec="milliseconds"), "run": run_id, "pane": pane.id,
                     "kind": kind, **data}
            events.append(event)
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
            if emit:
                emit(event)

        model = model or self.model_factory()
        async with Client(self.transport_factory(pane.token)) as client:
            me = (await client.call_tool("whoami", {}, raise_on_error=False))
            who = _payload(me)
            tools = [
                ToolSpec(t.name, t.description or "", t.input_schema or {"type": "object", "properties": {}})
                for t in await client.list_tools()
            ]
            schemas = {t.name: t.input_schema for t in tools}
            system = SYSTEM.format(
                name=who.get("name", pane.title), team=who.get("team", "?"),
                started_by=who.get("started_by") or pane.started_by,
                now=datetime.now().strftime("%A %d %B %Y, %I:%M %p"),
            )
            log("run_start", message=message, model=model.name, agent=who.get("agent"), tools=sorted(schemas))
            model.start(system, tools, message)

            calls = 0
            steps = 0
            reply = ""
            owed: dict[str, Any] | None = None  # a next_action not yet followed
            reminded = False
            while True:
                if steps >= MAX_STEPS or calls >= MAX_TOOL_CALLS:
                    reply = reply or "I stopped: this run hit its limit of steps or tool calls."
                    log("cap_reached", steps=steps, tool_calls=calls)
                    break
                steps += 1
                turn = await self._next_turn(model, log)
                log("model_choice", step=steps, text=turn.text,
                    tool_calls=[{"tool": c.name, "arguments": c.arguments} for c in turn.tool_calls])
                if not turn.tool_calls:
                    if owed and not reminded:
                        reminded = True
                        nudge = (f"Before you reply: the last refusal's next_action is "
                                 f"{json.dumps(owed, ensure_ascii=False)}. Do it now.")
                        log("next_action_reminder", next_action=owed)
                        model.add_user(nudge)
                        continue
                    reply = turn.text or ""
                    break
                results: list[tuple[ToolCall, dict[str, Any]]] = []
                for call in turn.tool_calls:
                    calls += 1
                    result = await self._call(client, call, schemas, run_id, calls, log)
                    results.append((call, result))
                    if owed and call.name == owed.get("tool"):
                        owed = None
                    nxt = ((result.get("error") or {}).get("next_action") or {}) if result.get("ok") is False else {}
                    if nxt.get("tool") and not (result.get("error") or {}).get("retryable"):
                        owed = nxt
                model.add_tool_results(results)
            log("final", reply=reply, steps=steps, tool_calls=calls)
        return RunResult(run_id, pane.id, reply, calls, steps, str(log_path), events)

    async def _next_turn(self, model: Model, log: Callable[..., None]) -> Any:
        """Ask the model for its next turn, waiting out a busy model.

        Retries after each wait in MODEL_RETRY_WAITS (default 2, 5 and 10
        seconds). If the model is still busy and GEMINI_FALLBACK_MODEL is set,
        switches to it and tries the same way once more, keeping the
        conversation. With no fallback set, the run stops with a plain message.
        """
        switched = False
        while True:
            waits = list(self.busy_waits)
            while True:
                try:
                    return await anyio.to_thread.run_sync(model.next_turn)
                except Exception as exc:  # noqa: BLE001 - only busy errors are waited out
                    if not model_busy(exc):
                        raise
                    if not waits:
                        break
                    wait = waits.pop(0)
                    log("model_busy", model=model.name, after_seconds=wait, error=type(exc).__name__)
                    await anyio.to_thread.run_sync(self.sleep, wait)
            fallback = getattr(model, "use_fallback", None)
            if not switched and fallback is not None and fallback():
                switched = True
                log("model_fallback", model=model.name)
                continue
            raise ModelBusy(
                f"The model ({model.name}) is busy right now and didn't answer after several tries. "
                "Nothing was changed by this step; send the message again in a minute."
            )

    async def _call(self, client: Client, call: ToolCall, schemas: dict[str, dict[str, Any]], run_id: str,
                    n: int, log: Callable[..., None]) -> dict[str, Any]:
        schema = schemas.get(call.name)
        if schema is None:
            result = {"ok": False, "error": {"error_code": "NOT_FOUND", "message": f"No tool {call.name}.",
                                             "retryable": False,
                                             "next_action": {"instruction": "Use one of the listed tools."},
                                             "details": {}}}
            log("tool_rejected", tool=call.name, arguments=call.arguments, result=result)
            return result
        args = dict(call.arguments)
        if "request_id" in (schema.get("properties") or {}) and not args.get("request_id"):
            args["request_id"] = f"{run_id}-{n}"
        try:
            jsonschema.validate(args, schema)
        except jsonschema.ValidationError as exc:
            result = {"ok": False, "error": {"error_code": "VALIDATION_ERROR",
                                             "message": f"Arguments for {call.name} don't fit its schema: {exc.message}",
                                             "retryable": False,
                                             "next_action": {"instruction": "Fix the arguments and call the tool again."},
                                             "details": {"checked": "before the call"}}}
            log("tool_rejected", tool=call.name, arguments=args, result=result)
            return result

        waits = list(RETRY_WAITS)
        while True:
            log("tool_call", tool=call.name, arguments=args)
            try:
                raw = await client.call_tool(call.name, args, raise_on_error=False)
                result = _payload(raw)
            except Exception as exc:  # noqa: BLE001 - a lost reply is retried like a retryable error
                result = {"ok": False, "error": {"error_code": "UPSTREAM_TIMEOUT",
                                                 "message": f"No reply from the server: {type(exc).__name__}",
                                                 "retryable": True,
                                                 "next_action": {"instruction": "Retry with the same request_id."},
                                                 "details": {"lost_reply": True}}}
            log("tool_result", tool=call.name, result=result)
            retryable = result.get("ok") is False and (result.get("error") or {}).get("retryable")
            if not retryable or not waits:
                return result
            wait = waits.pop(0)
            log("retry", tool=call.name, after_seconds=wait, request_id=args.get("request_id"))
            await anyio.to_thread.run_sync(self.sleep, wait)
