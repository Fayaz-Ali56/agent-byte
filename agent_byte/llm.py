"""LLM clients for Agent Byte.

Two interchangeable brains:

* GeminiClient - the real brain. Uses Google's function calling
  (google-genai SDK, key in .env). This is what runs at the demo.
* MockClient   - an offline stand-in so every demo and test runs with
  NO API key and NO network. It follows a scripted plan through the
  same agent loop, which is how the evidence logs were produced.
  The loop, tools and memory are 100% real; only the brain is scripted.
"""
from __future__ import annotations

import ast
import json
import os
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ToolSpec:
    """Everything the LLM needs to pick and call a tool correctly."""
    name: str
    description: str      # read by the LLM when choosing tools
    parameters: dict      # JSON-schema of the arguments
    function: Callable[..., dict]


@dataclass
class LLMResponse:
    content: str = ""                          # final text ("" while acting)
    tool_calls: list[dict] = field(default_factory=list)  # [{name, arguments}]


# --------------------------------------------------------------------------- #
# Mock brain (offline, deterministic)
# --------------------------------------------------------------------------- #
class MockClient:
    """Scripted brain: pops the next step from a plan.

    step = {"tool": name, "args": {...}}  -> emit a tool call
    step = {"text": "..."}                -> emit final text
    step = {"fn": callable}               -> call fn(history) -> step
    """

    def __init__(self, plan: list[dict], persona: str = "Byte"):
        self.plan = list(plan)
        self.persona = persona

    def respond(self, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse:
        if not self.plan:
            return LLMResponse(content="(mock brain has no next step)")
        step = self.plan.pop(0)
        while callable(step.get("fn")):
            step = step["fn"](messages)
        if "tool" in step:
            return LLMResponse(tool_calls=[{"name": step["tool"],
                                            "arguments": step["args"]}])
        return LLMResponse(content=step["text"])


# --------------------------------------------------------------------------- #
# Real brain: Gemini function calling
# --------------------------------------------------------------------------- #
class GeminiClient:
    """Talks to Gemini via the google-genai SDK (key from .env).

    Falls back gracefully: if the SDK or key is missing, every respond()
    raises a clear error telling you to set GEMINI_API_KEY or use --mock.
    """

    MODEL = "gemini-2.0-flash"

    def __init__(self, api_key: str | None = None):
        try:
            from google import genai  # noqa: F401
        except ImportError as exc:
            raise RuntimeError(
                "google-genai not installed. Run: pip install -r requirements.txt"
            ) from exc
        key = api_key or os.getenv("GEMINI_API_KEY")
        if not key:
            raise RuntimeError(
                "GEMINI_API_KEY missing. Put it in .env (never commit it) "
                "or run demos with --mock."
            )
        from google import genai
        self._genai = genai
        self._client = genai.Client(api_key=key)

    def respond(self, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse:
        from google.genai import types

        # translate our message list into genai Content objects
        contents = []
        pending_tool_calls = {}   # call_id -> name
        # The short-term buffer is a sliding window, so it can start in the
        # middle of an exchange (a tool result with no call before it). Gemini
        # rejects that, so begin the history at the first user message.
        first_user = next((i for i, m in enumerate(messages)
                           if m["role"] == "user"), None)
        if first_user is not None:
            messages = [m for i, m in enumerate(messages)
                        if m["role"] == "system" or i >= first_user]
        for m in messages:
            if m["role"] == "system":
                continue  # system prompt is set via config below
            elif m["role"] == "tool":
                # find the most recent unmatched assistant tool-call name
                name = next(reversed(pending_tool_calls.values()), "tool")
                contents.append(types.Content(
                    role="user",   # Gemini: function results go back as "user"
                    parts=[types.Part.from_function_response(
                        name=name, response={"result": m["content"]})]))
            else:
                text = m["content"]
                if text.startswith("[calls ") and text.endswith(")]"):
                    head = text[len("[calls "):-1]          # name(args)
                    name, _, argstr = head.partition("(")
                    argstr = argstr[:-1]                      # drop the final ")"
                    try:
                        call_args = json.loads(argstr) if argstr else {}
                    except json.JSONDecodeError:              # older python-repr logs
                        call_args = ast.literal_eval(argstr)
                    call_id = f"call_{len(pending_tool_calls)}"
                    pending_tool_calls[call_id] = name.strip()
                    contents.append(types.Content(
                        role="model",
                        parts=[types.Part.from_function_call(
                            name=name.strip(),
                            args=call_args)]))
                else:
                    role = "model" if m["role"] == "assistant" else "user"
                    contents.append(types.Content(
                        role=role, parts=[types.Part.from_text(text=text)]))

        sys_text = next((m["content"] for m in messages if m["role"] == "system"), "")
        declarations = [
            types.FunctionDeclaration(
                name=s.name,
                description=s.description,
                parameters_json_schema=s.parameters,
            )
            for s in tools
        ]
        config = types.GenerateContentConfig(
            system_instruction=sys_text,
            tools=[types.Tool(function_declarations=declarations)],
        )
        resp = self._client.models.generate_content(
            model=self.MODEL, contents=contents, config=config
        )
        out = LLMResponse()
        for cand in resp.candidates or []:
            for part in cand.content.parts or []:
                if part.function_call:
                    out.tool_calls.append({
                        "name": part.function_call.name,
                        "arguments": dict(part.function_call.args or {}),
                    })
                elif part.text:
                    out.content += part.text
        return out
