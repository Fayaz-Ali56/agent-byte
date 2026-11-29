"""Level 1 evidence: tools work alone, through the agent, and the agent
knows when NOT to use a tool. Output -> evidence_logs/level1_tools.log"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _helpers import ROOT, fresh_notebook, run_and_log  # noqa: E402

from agent_byte import tools as T  # noqa: E402
from agent_byte.agent import AgentByte  # noqa: E402
from agent_byte.llm import MockClient  # noqa: E402

LOG = ROOT / "evidence_logs" / "level1_tools.log"


def main() -> None:
    print("PART A - each gadget alone (unit tests)")
    print("-" * 72)
    print("search_clue('mud')      ->", T.search_clue("mud")["matches"][0]["id"],
          T.search_clue("mud")["matches"][0]["text"][:60], "...")
    print("decode_message(...)     ->", T.decode_message("FUXPEV OHDG", 3)["decoded"])
    print("check_alibi('chef tensor') -> confirmed until",
          T.check_alibi("chef tensor")["confirmed_until"])
    bad = T.check_alibi("Sherlock Holmes")
    print("check_alibi(bad input)  ->", bad["error"], "| valid:", bad["valid_suspects"])
    print("travel_time('Library')  ->", T.travel_time("Library")["minutes_on_foot"], "minutes")
    print("travel_time('Mars')     ->", T.travel_time("Mars")["error"], "| valid:", T.travel_time("Mars")["valid_places"])
    print("add_minutes('13:10', 8) ->", T.add_minutes("13:10", 8)["result"])

    print()
    print("PART B - through the agent: 'What does the secret note say?'")
    print("-" * 72)

    def decode_plan_fn(messages):
        res = {}
        for m in reversed(messages):
            if m["role"] == "tool" and "shift" in m["content"]:
                res = __import__("json").loads(m["content"]); break
        return {"tool": "decode_message",
                "args": {"text": res["matches"][0]["text"].split("shift 3: ")[1],
                         "shift": 3}}

    agent = AgentByte(
        brain=MockClient([
            {"tool": "search_clue", "args": {"keyword": "cipher"}},
            {"fn": decode_plan_fn},
            {"text": 'The note is a Caesar cipher, shift 3. Decoded it reads: '
                     '"CRUMBS LEAD TO A QUIET PLACE" - the thief left a crumb trail.'},
        ]),
        notebook=fresh_notebook(),
        log=print,
    )
    agent.ask("What does the secret note say?")

    print()
    print("PART C - through the agent: 'What is a Caesar cipher?' (NO tool expected)")
    print("-" * 72)
    brain2 = MockClient([
        {"text": "A Caesar cipher is a substitution cipher where each letter is "
                 "shifted a fixed number of places in the alphabet - general "
                 "knowledge, so no gadgets needed, partner."}
    ])
    agent.brain = brain2
    agent.ask("What is a Caesar cipher?")
    n_tool_calls = sum(1 for m in agent.buffer.messages if m["role"] == "tool")
    print(f"[proof] tool calls used for the general-knowledge question: {n_tool_calls}")


if __name__ == "__main__":
    run_and_log(LOG, "LEVEL 1 - The Toolsmith's Workshop (tool vs no-tool proof)", main)
    print("log saved:", LOG)
