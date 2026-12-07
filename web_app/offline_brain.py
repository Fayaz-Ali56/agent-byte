"""Offline brain for the Agent Byte web interface.

This is intentionally a *brain only*: AgentByte still owns the loop, calls the
real gadget belt, and writes to the real notebook. The scripted planner exists
so the website is demoable on any machine with no API key and no
network. All case facts are loaded from the selected case JSON at runtime.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from agent_byte.llm import LLMResponse


def _tool(name: str, **args):
    return {"tool": name, "args": args}


def _text(text: str):
    return {"text": text}


def _minutes(clock: str) -> int:
    hh, mm = map(int, clock.split(":"))
    return hh * 60 + mm


def _clock(minutes: int) -> str:
    return f"{(minutes // 60) % 24:02d}:{minutes % 60:02d}"


class WebMockBrain:
    """A deterministic, keyword-driven stand-in for Gemini.

    It is more helpful than the original MockClient because it can answer
    natural web-chat questions. It still uses the same ToolSpec contracts and
    the same AgentByte think -> act -> observe -> remember -> report loop.
    """

    def __init__(self, case_path: str | Path):
        self.case_path = Path(case_path)
        self.case = json.loads(self.case_path.read_text(encoding="utf-8"))
        self.question = ""
        self.plan: list[dict] = []

    # ------------------------------------------------------------------ #
    # public brain API used by AgentByte
    # ------------------------------------------------------------------ #
    def respond(self, messages: list[dict], tools) -> LLMResponse:
        # A new turn starts whenever the newest message is the user's question.
        # (AgentByte never tells the brain the question separately, so we read
        # it from the conversation, and we always throw away any stale plan.)
        if messages and messages[-1].get("role") == "user":
            self.plan = []
            self._make_plan(messages[-1].get("content", ""))

        # Only reason about THIS turn: older turns stay in the buffer but must
        # not leak into "last tool result" lookups (e.g. a previous alibi check).
        messages = self._current_turn(messages)

        if not self.plan:
            return LLMResponse(content=self._fallback_answer())

        step = self.plan.pop(0)
        while callable(step.get("fn")):
            step = step["fn"](messages)
            if not isinstance(step, dict):  # a formatter returned plain text
                return self._finish(str(step))

        if "tool" in step:
            return LLMResponse(tool_calls=[{
                "name": step["tool"],
                "arguments": step["args"],
            }])
        return self._finish(step.get("text", self._fallback_answer()))

    def _finish(self, text: str) -> LLMResponse:
        """A text reply ends the turn, so any leftover plan steps are dropped."""
        self.plan = []
        return LLMResponse(content=text)

    @staticmethod
    def _current_turn(messages: list[dict]) -> list[dict]:
        """Messages from the latest user question onward."""
        for i in range(len(messages) - 1, -1, -1):
            if messages[i].get("role") == "user":
                return messages[i:]
        return messages

    # ------------------------------------------------------------------ #
    # plan construction
    # ------------------------------------------------------------------ #
    def _make_plan(self, question: str) -> None:
        q = question.lower().strip()
        self.question = question

        if not q:
            self.plan = [_text("Ask me a question, Detective. For example: "
                               "`Agent Byte, solve the case.`")]
            return

        if re.search(r"\b(hello|hi|hey|salam|aoa)\b", q) and len(q) < 25:
            self.plan = [_text(
                "Agent Byte online. I have my gadget belt and case notebook ready. "
                "Ask me to solve the case, inspect a clue, verify an alibi, or explain my tools."
            )]
            return

        if "caesar" in q and "cipher" in q and not any(w in q for w in ("decode", "note")):
            self.plan = [_text(
                "A Caesar cipher moves each letter a fixed number of positions in the alphabet. "
                "To decode it, shift every letter backward by the stated key. "
                "In this case, the note itself should be decoded with my `decode_message` tool "
                "so the character-level arithmetic is done by code, not guessed by me."
            )]
            return

        if any(phrase in q for phrase in ("solve", "who took", "who stole", "final report", "accuse", "verdict", "culprit")):
            self.plan = self._solve_plan()
            return

        if "decode" in q or "cipher" in q:
            self.plan = self._decode_plan()
            return

        suspect = self._find_suspect(q)
        if suspect:
            self.plan = self._suspect_plan(suspect)
            return

        if any(word in q for word in ("notebook", "remember", "memory", "notes", "recall")):
            self.plan = [
                _tool("recall_notes", kind=None, keyword=None),
                {"fn": self._answer_from_notebook},
            ]
            return

        if any(word in q for word in ("tool", "gadget", "function calling", "belt")):
            self.plan = [_text(
                "My gadget belt has five case tools: `search_clue` finds evidence by keyword; "
                "`decode_message` decodes Caesar text; `check_alibi` reads confirmed whereabouts; "
                "`travel_time` reads the campus walking map; and `add_minutes` performs clock arithmetic. "
                "My notebook adds `save_note`, `recall_notes`, and `retract_note`, so evidence is remembered "
                "and corrected without deleting the audit trail."
            )]
            return

        if any(word in q for word in ("clue", "evidence", "footprint", "mud", "crumb", "cctv", "camera", "sprinkler")):
            keyword = self._pick_keyword(q)
            self.plan = [
                _tool("search_clue", keyword=keyword),
                {"fn": self._answer_from_search},
            ]
            return

        if any(word in q for word in ("case", "suspect")):
            self.plan = [_text(self._case_overview())]
            return

        self.plan = [_text(
            "I can help with this case, but I need a detective-style instruction. Try: "
            "`Agent Byte, solve the case`, `decode the note`, `check the alibi of Librarian Loss`, "
            "or `show me the notebook`."
        )]

    def _solve_plan(self) -> list[dict]:
        plan = [
            _tool("recall_notes", kind=None, keyword=None),
            _tool("search_clue", keyword="time"),
            _tool("search_clue", keyword="crumbs"),
            self._dynamic_decode_step(),
            self._dynamic_note_step(
                "clue",
                "Decoded note",
                "Evidence note decoded by decode_message",
                0.9,
            ),
        ]
        for suspect in self.case.get("suspects", []):
            plan.extend(self._suspect_steps(suspect))
        plan.append({"fn": self._final_report})
        return plan

    def _decode_plan(self) -> list[dict]:
        return [
            _tool("search_clue", keyword="cipher"),
            self._dynamic_decode_step(),
            self._dynamic_note_step(
                "clue",
                "Decoded note",
                "Evidence note decoded by decode_message",
                0.9,
            ),
            {"fn": self._answer_from_decode},
        ]

    def _suspect_plan(self, suspect: str) -> list[dict]:
        return [
            *self._suspect_steps(suspect),
            {"fn": lambda messages: self._suspect_summary(suspect)},
        ]

    def _suspect_steps(self, suspect: str) -> list[dict]:
        return [
            _tool("check_alibi", suspect=suspect),
            {"fn": lambda messages, s=suspect: self._travel_step(s)},
            {"fn": lambda messages, s=suspect: self._add_step(s)},
            {"fn": lambda messages, s=suspect: self._suspect_note_step(s)},
        ]

    # ------------------------------------------------------------------ #
    # dynamic tool-call builders (fn steps)
    # ------------------------------------------------------------------ #
    def _dynamic_decode_step(self):
        def step(messages: list[dict]):
            texts: list[str] = []
            for result in self._all_tool_results(messages, "search_clue"):
                texts.extend(m.get("text", "") for m in result.get("matches", []))
            texts.extend(c.get("text", "") for c in self.case.get("clues", []))
            for text in texts:
                match = re.search(r"shift\s+(-?\d+)\s*:\s*([A-Za-z ]+)", text)
                if match:
                    return _tool("decode_message", text=match.group(2).strip(),
                                 shift=int(match.group(1)))
            return _text("I could not find a Caesar note with a readable shift in the case file.")
        return {"fn": step}

    def _dynamic_note_step(self, kind: str, prefix: str, source: str, confidence: float):
        def step(messages: list[dict]):
            decoded = self._last_tool_result(messages, "decode_message")
            if isinstance(decoded, dict) and decoded.get("decoded"):
                text = f"{prefix}: '{decoded['decoded']}'."
            else:
                text = f"{prefix}: see the most recent tool result."
            return _tool(
                "save_note",
                kind=kind,
                text=text,
                source=source,
                confidence=confidence,
            )
        return {"fn": step}

    def _travel_step(self, suspect: str):
        alibi = self.case.get("alibis", {}).get(suspect, {})
        return _tool("travel_time", place=alibi.get("place", "Unknown"))

    def _add_step(self, suspect: str):
        alibi = self.case.get("alibis", {}).get(suspect, {})
        place = alibi.get("place", "")
        minutes = self.case.get("travel_minutes_to_scene", {}).get(place, 0)
        return _tool(
            "add_minutes",
            time_str=alibi.get("confirmed_until", "00:00"),
            minutes=minutes,
        )

    def _suspect_note_step(self, suspect: str):
        def step(messages: list[dict]):
            alibi = self._last_tool_result(messages, "check_alibi")
            travel = self._last_tool_result(messages, "travel_time")
            added = self._last_tool_result(messages, "add_minutes")
            if not isinstance(alibi, dict) or alibi.get("error"):
                return _text(f"I could not verify {suspect}'s alibi.")
            arrival = added.get("result", "unknown") if isinstance(added, dict) else "unknown"
            start, end = self._theft_window()
            ruled_out = False
            if arrival != "unknown" and end is not None:
                ruled_out = _minutes(arrival) > end
            if ruled_out:
                text = (f"{suspect} RULED OUT: confirmed at {alibi.get('place')} until "
                        f"{alibi.get('confirmed_until')}; +{travel.get('minutes_on_foot', '?')} min walk "
                        f"= earliest arrival {arrival}, after the window.")
                confidence = 0.95
            else:
                text = (f"{suspect}: confirmed at {alibi.get('place')} until "
                        f"{alibi.get('confirmed_until')}; +{travel.get('minutes_on_foot', '?')} min walk "
                        f"= earliest arrival {arrival}, inside/possibly inside the window.")
                confidence = 0.85
            return _tool(
                "save_note",
                kind="suspect_status",
                text=text,
                source=f"{alibi.get('source', 'case file')} + travel_time + add_minutes",
                confidence=confidence,
            )
        return {"fn": step}

    # ------------------------------------------------------------------ #
    # dynamic final answers
    # ------------------------------------------------------------------ #
    def _final_report(self, messages: list[dict]):
        start, end = self._theft_window()
        decoded = self._last_tool_result(messages, "decode_message")
        crumbs = self._search_result_by_keyword(messages, "crumbs")
        add_results = self._all_tool_results(messages, "add_minutes")

        rows = []
        possible = []
        for suspect, added in zip(self.case.get("suspects", []), add_results):
            arrival = added.get("result", "?") if isinstance(added, dict) else "?"
            alibi = self.case.get("alibis", {}).get(suspect, {})
            place = alibi.get("place", "?")
            walk = self.case.get("travel_minutes_to_scene", {}).get(place, "?")
            is_possible = arrival != "?" and end is not None and start <= _minutes(arrival) <= end
            if is_possible:
                possible.append(suspect)
            rows.append((suspect, place, alibi.get("confirmed_until", "?"), walk, arrival, is_possible))

        lines = [
            "FINAL REPORT — Agent Byte",
            f"Case: {self.case.get('case_title', 'Unknown case')}",
            f"Theft window: {_clock(start) if start is not None else 'unknown'}–{_clock(end) if end is not None else 'unknown'}",
            "",
            "Suspect timeline:",
        ]
        for suspect, place, until, walk, arrival, is_possible in rows:
            verdict = "COULD HAVE DONE IT" if is_possible else "ruled out"
            lines.append(f"• {suspect}: {place} until {until}; +{walk} min → earliest {arrival} — {verdict}")

        if decoded and decoded.get("decoded"):
            lines.extend(["", f"Decoded note: “{decoded['decoded']}”"])
        if crumbs and crumbs.get("matches"):
            lines.extend(["", f"Physical trail: {crumbs['matches'][0].get('text', '')}"])

        lines.extend(["", "Verdict:"])
        if len(possible) == 1:
            confidence = 0.85 if any(n.get("status") == "retracted" for n in self._notebook_notes(messages)) else 0.8
            lines.append(f"{possible[0]} — confidence {confidence:.2f}.")
            lines.append("Reason: only this suspect could arrive inside the theft window; the note and crumb trail support the route.")
        elif possible:
            lines.append("Further investigation needed: " + ", ".join(possible))
        else:
            lines.append("No suspect fits the window with the available evidence.")

        lines.extend([
            "",
            "Method: recall → search clues → decode → verify alibis → compute walking arrivals → save notebook notes → report.",
            "The accusation above comes from the tool outputs and notebook, not from a hard-coded answer.",
        ])
        return "\n".join(lines)

    def _answer_from_search(self, messages: list[dict]):
        result = self._last_tool_result(messages, "search_clue")
        if not isinstance(result, dict):
            return "The clue search returned no readable result."
        matches = result.get("matches", [])
        if not matches:
            return result.get("message", "No matching clue was found.")
        lines = ["Here is what the case file says:"]
        for match in matches[:4]:
            lines.append(f"• {match.get('id')}: {match.get('text')} "
                         f"(source: {match.get('source')}; reliability: {match.get('reliability')})")
        return "\n".join(lines)

    def _answer_from_decode(self, messages: list[dict]):
        decoded = self._last_tool_result(messages, "decode_message")
        if isinstance(decoded, dict) and decoded.get("decoded"):
            return (f"Decoded message: “{decoded['decoded']}”\n\n"
                    "I saved this finding to the long-term notebook with its source and confidence.")
        return "I could not decode a note from the current case file."

    def _answer_from_notebook(self, messages: list[dict]):
        result = self._last_tool_result(messages, "recall_notes")
        notes = result.get("notes", []) if isinstance(result, dict) else []
        if not notes:
            return "My notebook is currently empty. Ask me to solve the case and I will save the important findings here."
        lines = [f"I have {len(notes)} active note{'s' if len(notes) != 1 else ''}:"]
        for note in notes[-8:]:
            lines.append(f"• #{note.get('id')} [{note.get('kind')}, {note.get('confidence')}] {note.get('text')}")
        return "\n".join(lines)

    def _suspect_summary(self, suspect: str) -> str:
        alibi = self.case.get("alibis", {}).get(suspect)
        if not alibi:
            return f"I do not have a record for {suspect}."
        place = alibi.get("place", "?")
        walk = self.case.get("travel_minutes_to_scene", {}).get(place, 0)
        arrival = _clock(_minutes(alibi.get("confirmed_until", "00:00")) + int(walk))
        start, end = self._theft_window()
        fits = end is not None and start <= _minutes(arrival) <= end
        verdict = "could have reached the scene inside the theft window" if fits else "is ruled out by the timing"
        return (f"{suspect} was confirmed at {place} from {alibi.get('confirmed_from')} to "
                f"{alibi.get('confirmed_until')} (source: {alibi.get('source')}). "
                f"The walk to the {self.case.get('scene', 'scene')} takes {walk} minutes, so the earliest "
                f"arrival is {arrival}. On that evidence, {suspect} {verdict}.")

    def _fallback_answer(self) -> str:
        return ("I am the offline demo brain. Try one of the quick actions: Solve the Case, "
                "Decode the Note, Check Alibis, or Show Notebook.")

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #
    def _find_suspect(self, q: str) -> str | None:
        for suspect in self.case.get("suspects", []):
            if suspect.lower() in q:
                return suspect
        aliases = {
            "pixel": "Prof. Pixel", "prof": "Prof. Pixel", "professor": "Prof. Pixel",
            "chef": "Chef Tensor", "tensor": "Chef Tensor",
            "gardener": "Gardener Gradient", "gradient": "Gardener Gradient",
            "librarian": "Librarian Loss", "loss": "Librarian Loss",
            "janitor": "Janitor Epoch", "epoch": "Janitor Epoch",
        }
        for key, suspect in aliases.items():
            if key in q:
                return suspect
        return None

    def _pick_keyword(self, q: str) -> str:
        for word in ("footprint", "footprints", "mud", "soil", "crumb", "crumbs", "cctv", "camera",
                     "sprinkler", "note", "cipher", "trail", "window", "time"):
            if word in q:
                return word
        return "clue"

    def _theft_window(self) -> tuple[int | None, int | None]:
        for clue in self.case.get("clues", []):
            text = clue.get("text", "")
            if "window" in text.lower():
                times = re.findall(r"\b\d{1,2}:\d{2}\b", text)
                if len(times) >= 2:
                    return _minutes(times[0]), _minutes(times[1])
        times = []
        for clue in self.case.get("clues", []):
            times.extend(re.findall(r"\b\d{1,2}:\d{2}\b", clue.get("text", "")))
        if len(times) >= 2:
            return _minutes(times[0]), _minutes(times[1])
        return None, None

    def _case_overview(self) -> str:
        suspects = ", ".join(self.case.get("suspects", []))
        return (f"{self.case.get('case_title', 'Case')}\n"
                f"Scene: {self.case.get('scene', 'unknown')}\n"
                f"Suspects: {suspects}\n\n"
                "Ask me to solve the case, decode the note, or check a specific alibi.")

    @staticmethod
    def _tool_messages(messages: list[dict]) -> list[dict]:
        return [json.loads(m["content"]) for m in messages
                if m.get("role") == "tool" and m.get("content", "").startswith("{")]

    @classmethod
    def _all_tool_results(cls, messages: list[dict], name: str) -> list[dict]:
        results = []
        last_call = None
        for m in messages:
            if m.get("role") == "assistant" and "[calls " in m.get("content", ""):
                try:
                    head = m["content"][m["content"].index("[calls ") + 7:m["content"].index("]")]
                    last_call = head.split("(", 1)[0]
                except Exception:
                    last_call = None
            elif m.get("role") == "tool" and last_call == name:
                try:
                    payload = json.loads(m["content"])
                except json.JSONDecodeError:
                    payload = {}
                results.append(payload)
        return results

    @classmethod
    def _last_tool_result(cls, messages: list[dict], name: str) -> dict | None:
        results = cls._all_tool_results(messages, name)
        return results[-1] if results else None

    @classmethod
    def _search_result_by_keyword(cls, messages: list[dict], keyword: str) -> dict | None:
        for result in cls._all_tool_results(messages, "search_clue"):
            for match in result.get("matches", []):
                if keyword.lower() in match.get("text", "").lower():
                    return result
        return None

    @staticmethod
    def _notebook_notes(messages: list[dict]) -> list[dict]:
        notes = []
        for payload in WebMockBrain._tool_messages(messages):
            saved = payload.get("saved")
            if isinstance(saved, dict):
                notes.append(saved)
            retracted = payload.get("retracted")
            if isinstance(retracted, dict):
                notes.append(retracted)
        return notes
