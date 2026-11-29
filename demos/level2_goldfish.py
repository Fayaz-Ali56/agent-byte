"""Level 2 evidence: the Goldfish Test - before vs after short-term memory."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _helpers import ROOT, fresh_notebook, run_and_log  # noqa: E402

from agent_byte.agent import AgentByte  # noqa: E402
from agent_byte.llm import MockClient  # noqa: E402

LOG = ROOT / "evidence_logs" / "level2_goldfish.log"

Q1 = "Check Prof. Pixel's alibi."
Q2 = "So, is he still a suspect?"
Q3 = "Who have we ruled out so far?"


def make_brain() -> MockClient:
    """A brain that answers WELL only if the evidence is in its window."""
    def q1(messages):
        return {"tool": "check_alibi", "args": {"suspect": "Prof. Pixel"}}

    def q1_done(messages):
        return {"text": "Prof. Pixel was confirmed in Lecture Hall B from "
                        "12:30 to 13:45 (class camera + QR attendance). "
                        "He is RULED OUT - he could not reach the Cafeteria "
                        "before the window closed. (Pixel ruled out so far.)"}

    def q2(messages):
        if any(m["role"] == "tool" and "confirmed_until" in m["content"]
               for m in messages):
            return {"text": "No - given the camera record placing him in "
                            "Lecture Hall B until 13:45, plus the 10-minute "
                            "walk, he is ruled out."}
        return {"text": "A suspect? We have not discussed anyone yet - who "
                        "do you mean? (memory failure)"}

    def q3(messages):
        if any("Pixel ruled out so far" in m["content"] for m in messages):
            return {"text": "So far we have ruled out Prof. Pixel (alibi: "
                            "Lecture Hall B until 13:45). No one else yet."}
        return {"text": "Ruled out? This is the first thing you have asked "
                        "me - I have no record of any suspects. (memory "
                        "failure)"}

    return MockClient([
        {"fn": q1}, {"fn": q1_done},
        {"fn": q2},
        {"fn": q3},
    ])


def run_test(use_memory: bool, n: int) -> tuple[list[str], bool]:
    brain = make_brain()
    agent = AgentByte(brain, fresh_notebook(), memory_size=n, log=print)
    answers = []
    for q in (Q1, Q2, Q3):
        if not use_memory:
            agent.buffer.clear()          # goldfish: only newest message
        answers.append(agent.ask(q))
    passed = "memory failure" not in answers[1] and "memory failure" not in answers[2]
    return answers, passed


def main() -> None:
    print("RUN A - no memory (goldfish mode, only newest message sent)")
    print("-" * 72)
    answers_a, _ = run_test(use_memory=False, n=1)
    for q, a in zip((Q1, Q2, Q3), answers_a):
        print(f"Q: {q}\nA: {a}\n")

    print("RUN B - short-term memory: sweep N for the smallest passing value")
    print("-" * 72)
    smallest = None
    for n in (2, 3, 4, 6, 8):
        answers_b, passed = run_test(use_memory=True, n=n)
        status = "PASS" if passed else "FAIL"
        print(f"N={n}: {status}  | Q2: {answers_b[1][:55]}...")
        if passed and smallest is None:
            smallest = n
    print()
    print(f"Smallest passing N = {smallest}.")
    print("MEMORY STRATEGY CHOSEN: sliding window of the last N=8 messages.")
    print("Justification: N=4 is the smallest that passes, but one tool "
          "exchange costs 4 messages (question + tool call + tool result + "
          "answer), so N=4 keeps barely half a turn. N=8 keeps the last two "
          "turns intact - the cheapest buffer that survives a full "
          "tool-using exchange. What we trade away: tokens, cost and a "
          "little latency grow with N, and events older than 8 messages "
          "fall out of short-term memory (that is what the notebook is "
          "for). Keeping EVERYTHING forever would bloat every call, slow "
          "the agent and eventually overflow the context window.")


if __name__ == "__main__":
    run_and_log(LOG, "LEVEL 2 - The Forgetful Detective (Goldfish Test)", main)
    print("log saved:", LOG)
