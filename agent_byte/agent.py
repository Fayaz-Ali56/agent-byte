"""The Agent Byte loop: think -> act -> observe -> remember -> report."""
from __future__ import annotations

import json
from pathlib import Path

from .llm import LLMResponse, ToolSpec
from .memory import ConversationBuffer
from .notebook import CaseNotebook
from . import tools as T

SYSTEM_PROMPT = """You are Agent Byte, a precise robot detective solving a
case. You have a gadget belt (tools) and a case notebook (long-term memory).
Rules:
1. Prefer tools over memory for facts: never invent suspect names, times
   or clues - read them from case_file.json through your tools.
2. Before calling a tool, check your active notebook notes: if the fact
   is already noted, use the note instead of re-calling the tool.
3. After every important finding, save a note with save_note (kind:
   clue, suspect_status or hypothesis; confidence 0-1; always cite source).
4. Treat hypotheses as low/medium confidence. When stronger evidence
   arrives, retract old notes with retract_note and a reason. NEVER delete.
5. Do all clock arithmetic with add_minutes - never compute times yourself.
6. Weigh evidence by source reliability: sensor/camera logs and physical
   evidence outrank eyewitnesses, who outrank anonymous tips.
7. If a question is general knowledge (e.g. "what is a Caesar cipher?"),
   answer directly WITHOUT tools. Knowing when NOT to use a tool is a skill.
8. Unknown tool arguments are not errors to fear: tools return helpful
   messages listing valid inputs."""


def build_toolbelt(notebook: CaseNotebook | None = None) -> list[ToolSpec]:
    """The gadget belt: case tools + memory tools (+ bonus add_minutes)."""
    belt = [
        ToolSpec(
            name="search_clue",
            description=T.search_clue.__doc__.strip().split("\n\n")[0],
            parameters={
                "type": "object",
                "properties": {
                    "keyword": {
                        "type": "string",
                        "description": "word or phrase to search in clues",
                    }
                },
                "required": ["keyword"],
            },
            function=T.search_clue,
        ),
        ToolSpec(
            name="decode_message",
            description=T.decode_message.__doc__.strip().split("\n\n")[0],
            parameters={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "cipher text"},
                    "shift": {"type": "integer", "description": "Caesar shift"},
                },
                "required": ["text", "shift"],
            },
            function=T.decode_message,
        ),
        ToolSpec(
            name="check_alibi",
            description=T.check_alibi.__doc__.strip().split("\n\n")[0],
            parameters={
                "type": "object",
                "properties": {
                    "suspect": {"type": "string", "description": "full name"}
                },
                "required": ["suspect"],
            },
            function=T.check_alibi,
        ),
        ToolSpec(
            name="travel_time",
            description=T.travel_time.__doc__.strip().split("\n\n")[0],
            parameters={
                "type": "object",
                "properties": {
                    "place": {"type": "string", "description": "building name"}
                },
                "required": ["place"],
            },
            function=T.travel_time,
        ),
        ToolSpec(
            name="add_minutes",
            description=T.add_minutes.__doc__.strip().split("\n\n")[0],
            parameters={
                "type": "object",
                "properties": {
                    "time_str": {"type": "string", "description": "HH:MM"},
                    "minutes": {"type": "integer"},
                },
                "required": ["time_str", "minutes"],
            },
            function=T.add_minutes,
        ),
    ]
    if notebook is not None:
        belt += [
            ToolSpec(
                name="save_note",
                description=(
                    "Save an important finding to the long-term case notebook. "
                    "Use after every key discovery, with source and confidence."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string",
                                 "enum": ["clue", "suspect_status", "hypothesis"]},
                        "text": {"type": "string"},
                        "source": {"type": "string"},
                        "confidence": {"type": "number"},
                    },
                    "required": ["kind", "text"],
                },
                function=lambda **kw: notebook.save_note(**kw),
            ),
            ToolSpec(
                name="recall_notes",
                description=(
                    "Search active notebook notes by kind and/or keyword. "
                    "Use BEFORE calling other tools to avoid re-lookup."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string"},
                        "keyword": {"type": "string"},
                    },
                },
                function=lambda **kw: notebook.recall_notes(**kw),
            ),
            ToolSpec(
                name="retract_note",
                description=(
                    "Mark a note as retracted WITH a reason when evidence "
                    "changes. Notes are never deleted - audit trail matters."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "note_id": {"type": "integer"},
                        "reason": {"type": "string"},
                    },
                    "required": ["note_id", "reason"],
                },
                function=lambda **kw: notebook.retract_note(**kw),
            ),
        ]
    return belt


class AgentByte:
    """The detective. Give him a brain (LLM client) and he works alone."""

    def __init__(self, brain, notebook: CaseNotebook,
                 memory_size: int = 8, log=None):
        self.brain = brain
        self.notebook = notebook
        self.buffer = ConversationBuffer(max_messages=memory_size)
        self.belt = build_toolbelt(notebook)
        self.log = log or (lambda *a: None)

    def _context(self) -> list[dict]:
        msgs = [{"role": "system", "content": SYSTEM_PROMPT}]
        active = self.notebook.active_summary()
        if active:
            msgs.append({
                "role": "system",
                "content": "Active notebook notes at startup: "
                           + json.dumps(active, ensure_ascii=False),
            })
        msgs += self.buffer.messages
        return msgs

    def ask(self, question: str, max_steps: int = 30) -> str:
        self.buffer.add("user", question)
        self.log(f"\n[You] {question}")
        for _ in range(max_steps):
            resp = self.brain.respond(self._context(), self.belt)
            if resp.tool_calls:
                for call in resp.tool_calls:
                    spec = next(s for s in self.belt if s.name == call["name"])
                    self.buffer.add("assistant",
                                    f"[calls {call['name']}({json.dumps(call['arguments'], ensure_ascii=False)})]")
                    self.log(f"[Byte] calls {call['name']} -> {call['arguments']}")
                    try:
                        result = spec.function(**call["arguments"])
                    except Exception as exc:  # belt never crashes the agent
                        result = {"error": f"{type(exc).__name__}: {exc}"}
                    self.buffer.add("tool", json.dumps(result, ensure_ascii=False))
                    self.log(f"[Tool {call['name']}] {json.dumps(result, ensure_ascii=False)}")
            else:
                self.buffer.add("assistant", resp.content)
                self.log(f"[Byte] {resp.content}")
                return resp.content
        return "(gave up after too many steps)"
