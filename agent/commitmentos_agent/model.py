"""Model adapters: the runner talks to one interface, whichever model sits behind it.

GeminiModel   Gemini Flash by default, with native function calling
ScriptedModel plays a fixed list of tool calls; for dry runs with no model key
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any]
    id: str | None = None


@dataclass
class ModelTurn:
    text: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)  # tokens in, out and thinking, when the model says


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


class Model(Protocol):
    name: str

    def start(self, system: str, tools: list[ToolSpec], user_message: str) -> None: ...

    def next_turn(self) -> ModelTurn: ...

    def add_tool_results(self, results: list[tuple[ToolCall, dict[str, Any]]]) -> None: ...

    def add_user(self, text: str) -> None: ...


def models_from_env() -> tuple[str | None, str | None]:
    """(main model, backup model) from .env: GEMINI_MODEL and GEMINI_FALLBACK_MODEL. Empty means not set."""
    main = os.environ.get("GEMINI_MODEL", "").strip() or None
    fallback = os.environ.get("GEMINI_FALLBACK_MODEL", "").strip() or None
    return main, fallback


DEFAULT_TIMEOUT_SECONDS = 30.0  # MODEL_TIMEOUT_SECONDS in .env overrides it


def timeout_from_env() -> float:
    """MODEL_TIMEOUT_SECONDS: how long one model call may take before it counts as slow and is retried."""
    raw = os.environ.get("MODEL_TIMEOUT_SECONDS", "").strip()
    try:
        value = float(raw) if raw else DEFAULT_TIMEOUT_SECONDS
    except ValueError:
        value = DEFAULT_TIMEOUT_SECONDS
    return value if value > 0 else DEFAULT_TIMEOUT_SECONDS


def thinking_from_env() -> str | None:
    """GEMINI_THINKING_LEVEL: minimal, low, medium or high. Empty leaves the model's own default."""
    return os.environ.get("GEMINI_THINKING_LEVEL", "").strip().lower() or None


class ModelTimeout(TimeoutError):
    """One model call took longer than MODEL_TIMEOUT_SECONDS."""


def _clean_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Drop keys Gemini's function declarations don't take."""
    drop = {"$schema", "title", "additionalProperties"}

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: walk(v) for k, v in node.items() if k not in drop}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


class GeminiModel:
    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        from google import genai

        key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise RuntimeError("Set GEMINI_API_KEY in .env to run the agents with Gemini.")
        main, fallback = models_from_env()
        self.name = model or main
        if not self.name:
            raise RuntimeError("Set GEMINI_MODEL in .env, for example GEMINI_MODEL=gemini-3.5-flash.")
        # The backup for when the main model stays busy; none unless GEMINI_FALLBACK_MODEL is set.
        self.fallback_name = fallback
        from google.genai import types

        self.timeout = timeout_from_env()
        self.thinking = thinking_from_env()
        # The SDK gives up after the timeout; the runner then retries or falls back.
        self._client = genai.Client(
            api_key=key, http_options=types.HttpOptions(timeout=int(self.timeout * 1000))
        )
        self._contents: list[Any] = []
        self._config: Any = None
        self._turn = 0  # a call the runner gave up on must not add its late answer

    def use_fallback(self) -> bool:
        """Switch to the fallback model, keeping the conversation. False if none is set."""
        if not self.fallback_name or self.fallback_name == self.name:
            return False
        self.name = self.fallback_name
        return True

    def start(self, system: str, tools: list[ToolSpec], user_message: str) -> None:
        from google.genai import types

        decls = [
            types.FunctionDeclaration(
                name=t.name, description=t.description, parameters_json_schema=_clean_schema(t.input_schema)
            )
            for t in tools
        ]
        self._config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=decls)],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0,
            thinking_config=types.ThinkingConfig(thinking_level=self.thinking) if self.thinking else None,
        )
        self._contents = [types.Content(role="user", parts=[types.Part.from_text(text=user_message)])]

    def abandon(self) -> None:
        """The runner stopped waiting for the call in flight; drop its answer if it comes."""
        self._turn += 1

    def next_turn(self) -> ModelTurn:
        self._turn += 1
        mine = self._turn
        try:
            resp = self._client.models.generate_content(model=self.name, contents=self._contents, config=self._config)
        except Exception as exc:
            if _timed_out(exc):
                raise ModelTimeout(f"{self.name} took longer than {self.timeout:g} s") from exc
            raise
        if mine != self._turn:
            raise ModelTimeout(f"{self.name} answered after the runner stopped waiting")
        meta = getattr(resp, "usage_metadata", None)
        usage = {k: v for k, v in {
            "tokens_in": getattr(meta, "prompt_token_count", None),
            "tokens_out": getattr(meta, "candidates_token_count", None),
            "tokens_thinking": getattr(meta, "thoughts_token_count", None),
        }.items() if isinstance(v, int)}
        candidate = resp.candidates[0] if resp.candidates else None
        if candidate is None or candidate.content is None:
            return ModelTurn(text="(The model returned nothing.)", usage=usage)
        # Keep the model's turn as it came, so its thought signatures go back with it.
        self._contents.append(candidate.content)
        calls, texts = [], []
        for part in candidate.content.parts or []:
            if part.function_call:
                calls.append(ToolCall(part.function_call.name, dict(part.function_call.args or {}), part.function_call.id))
            elif part.text and not part.thought:
                texts.append(part.text)
        # The parts of one answer are pieces of the same text, cut anywhere, even inside a sentence.
        return ModelTurn(text="".join(texts).strip() or None, tool_calls=calls, usage=usage)

    def add_tool_results(self, results: list[tuple[ToolCall, dict[str, Any]]]) -> None:
        from google.genai import types

        parts = [
            types.Part.from_function_response(name=call.name, response={"result": result}, id=call.id)
            for call, result in results
        ]
        self._contents.append(types.Content(role="user", parts=parts))

    def add_user(self, text: str) -> None:
        from google.genai import types

        self._contents.append(types.Content(role="user", parts=[types.Part.from_text(text=text)]))


def _timed_out(exc: BaseException) -> bool:
    """True when an SDK or network error means the call ran out of time."""
    seen: BaseException | None = exc
    while seen is not None:
        if isinstance(seen, TimeoutError) or "Timeout" in type(seen).__name__:
            return True
        text = str(seen)
        if "timed out" in text.lower() or "DEADLINE_EXCEEDED" in text:
            return True
        seen = seen.__cause__ or seen.__context__
    return False


class ScriptedModel:
    """Calls the listed tools in order, then replies with the final text.

    A step may be {"tool": name, "arguments": {...}} or {"follow_next_action": true},
    which calls whatever next_action the last refusal named.
    """

    name = "scripted"

    def __init__(self, steps: list[dict[str, Any]], final: str = "Done.") -> None:
        self.steps = list(steps)
        self.final = final
        self._last: dict[str, Any] | None = None
        self._i = 0

    def start(self, system: str, tools: list[ToolSpec], user_message: str) -> None:
        self._i = 0

    def next_turn(self) -> ModelTurn:
        while self._i < len(self.steps):
            step = self.steps[self._i]
            self._i += 1
            if step.get("follow_next_action"):
                nxt = ((self._last or {}).get("error") or {}).get("next_action") or {}
                if nxt.get("tool"):
                    return ModelTurn(None, [ToolCall(nxt["tool"], dict(nxt.get("arguments") or {}))])
                continue
            return ModelTurn(None, [ToolCall(step["tool"], dict(step.get("arguments") or {}))])
        return ModelTurn(self.final)

    def add_tool_results(self, results: list[tuple[ToolCall, dict[str, Any]]]) -> None:
        self._last = results[-1][1] if results else None

    def add_user(self, text: str) -> None:
        return None


def describe(result: dict[str, Any]) -> str:
    return json.dumps(result, ensure_ascii=False)[:2000]
