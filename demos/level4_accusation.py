"""Level 4 evidence: the Grand Accusation + the anonymous tip.

Continues from the Level 3 notebook (3 suspects already ruled out - the
agent checks the notebook first and never re-calls those tools).
Output -> evidence_logs/level4_accusation.log
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _helpers import ROOT, run_and_log  # noqa: E402

from agent_byte.agent import AgentByte  # noqa: E402
from agent_byte.llm import MockClient  # noqa: E402
from agent_byte.notebook import CaseNotebook  # noqa: E402

LOG = ROOT / "evidence_logs" / "level4_accusation.log"
NB_PATH = ROOT / "case_notebook.json"


def last_result(messages, marker):
    for m in reversed(messages):
        if m["role"] == "tool" and marker in m["content"]:
            try:
                return json.loads(m["content"])
            except json.JSONDecodeError:
                return {}
    return {}


def travel_for_last_alibi(messages):
    r = last_result(messages, "confirmed_until")
    return {"tool": "travel_time", "args": {"place": r["place"]}}


def add_for_last(messages):
    a = last_result(messages, "confirmed_until")
    t = last_result(messages, "minutes_on_foot")
    return {"tool": "add_minutes",
            "args": {"time_str": a["confirmed_until"],
                     "minutes": t["minutes_on_foot"]}}


FINAL_REPORT = """FINAL REPORT - The Case of the Vanished Samosa Tray
Theft window: 13:00-13:30 (CCTV froze 13:00, tray missing at 13:30).

SUSPECT          LAST CONFIRMED      TRAVEL  EARLIEST ARRIVAL  COULD DO IT?
Prof. Pixel      Lecture Hall B      10 min  13:55             NO  (C7)
                 until 13:45
Chef Tensor      Kitchen             2 min   13:37             NO  (C6)
                 until 13:35
Gardener         Garden              5 min   13:33             NO  (C5)
Gradient         until 13:28
Librarian Loss   Library             8 min   13:18             YES (C4, C8)
                 until 13:10
Janitor Epoch    Hall C              4 min   13:34             NO  (C9)
                 until 13:30

VERDICT: Librarian Loss took the tray. Confidence: 0.85.
Only she could physically reach the Cafeteria inside the window: free at
13:10, 8-minute walk, earliest arrival 13:18. The decoded note said
"CRUMBS LEAD TO A QUIET PLACE" and the crumb trail leads to the Library
book-drop slot - her own turf, quiet, no scan after 13:10.

TRAIL: C1 (window) -> C3 (cipher note) -> decode: "crumbs lead to a quiet
place" -> C4 (crumb trail to Library) -> C8 (Loss leaves Library 13:10,
no scan after) -> arrival math 13:10+8=13:18 -> alibi checks rule out
the other four (C5, C6, C7, C9).

DOUBTS: The tray itself was not found in the Library. If a scan shows
Loss re-entering without it, or if the CCTV freeze proves to be an
inside job, the verdict weakens. Confidence stays below 1.0 on purpose."""


TIP_REPLY = """New tip logged: kind=clue, confidence 0.20, marked
UNVERIFIED anonymous phone call - well below the notebook's sensor-log
notes (0.95).

WEIGHING THE SOURCES (my trust policy):
1. Sensor/camera logs and physical evidence (C5 sprinkler log: Gardener
   in the garden until 13:28) - high reliability.
2. Eyewitnesses with identity - medium.
3. Anonymous tips - low. No identity, no corroboration, contradicts a
   high-reliability controller log.

DECISION: the verdict STANDS. The tip claims the Gardener was near the
cafeteria at 13:15, but the sprinkler controller logged him watering
the rose garden continuously until 13:28, and his confirmed arrival
at the Cafeteria could be no earlier than 13:33 - after the window.
One anonymous voice does not outrank a machine log. The note stays in
the notebook, unretracted, as a low-confidence record - if independent
evidence ever corroborates it, I will revisit the case. Herring
spotted twice, partner."""


def main() -> None:
    nb = CaseNotebook(NB_PATH)   # notebook from Level 3 survives

    def decode_note(messages):
        r = last_result(messages, "matches")
        cipher_text = r["matches"][0]["text"].split("shift 3: ")[1]
        return {"tool": "decode_message",
                "args": {"text": cipher_text, "shift": 3}}

    def save_window(messages):
        return {"tool": "save_note", "args": {
            "kind": "clue",
            "text": "Theft window is 13:00-13:30 (CCTV froze 13:00, tray "
                    "missing at 13:30).",
            "source": "Cafeteria CCTV (C1)", "confidence": 0.9}}

    def save_decoded(messages):
        r = last_result(messages, "decoded")
        return {"tool": "save_note", "args": {
            "kind": "clue",
            "text": f"Decoded note: {r['decoded']!r}.",
            "source": "Evidence bag #3 (C3), decoded with decode_message",
            "confidence": 0.9}}

    def save_crumbs(messages):
        return {"tool": "save_note", "args": {
            "kind": "clue",
            "text": "Samosa crumb trail leads from counter to the Library "
                    "Return Desk book-drop slot.",
            "source": "Photo evidence (C4)", "confidence": 0.9}}

    def save_loss_arrival(messages):
        t = last_result(messages, "result")
        return {"tool": "save_note", "args": {
            "kind": "suspect_status",
            "text": f"Librarian Loss: confirmed in Library until 13:10; "
                    f"8-min walk -> earliest arrival {t['result']}, INSIDE "
                    f"the window. Could have done it.",
            "source": "Library gate log (C8) + travel_time + add_minutes",
            "confidence": 0.9}}

    def save_epoch_out(messages):
        t = last_result(messages, "result")
        return {"tool": "save_note", "args": {
            "kind": "suspect_status",
            "text": f"Janitor Epoch RULED OUT: confirmed in Hall C until "
                    f"13:30; 4-min walk -> earliest arrival {t['result']}, "
                    f"after the window.",
            "source": "Floor-robot camera (C9)", "confidence": 0.95}}

    brain = MockClient([
        {"tool": "recall_notes", "args": {}},          # habit: notebook first
        {"tool": "search_clue", "args": {"keyword": "time"}},
        {"fn": save_window},
        {"tool": "search_clue", "args": {"keyword": "cipher"}},
        {"fn": decode_note},
        {"fn": save_decoded},
        {"tool": "search_clue", "args": {"keyword": "crumbs"}},
        {"fn": save_crumbs},
        {"tool": "check_alibi", "args": {"suspect": "Librarian Loss"}},
        {"fn": travel_for_last_alibi},
        {"fn": add_for_last},
        {"fn": save_loss_arrival},
        {"tool": "check_alibi", "args": {"suspect": "Janitor Epoch"}},
        {"fn": travel_for_last_alibi},
        {"fn": add_for_last},
        {"fn": save_epoch_out},
        {"text": FINAL_REPORT},
        # ---- the late anonymous tip ----
        {"tool": "save_note", "args": {
            "kind": "clue",
            "text": "UNVERIFIED anonymous tip: caller claims the Gardener "
                    "was near the cafeteria at 13:15.",
            "source": "Anonymous phone call (T1)", "confidence": 0.2}},
        {"tool": "recall_notes", "args": {"keyword": "Gardener"}},
        {"text": TIP_REPLY},
    ])

    agent = AgentByte(brain, nb, log=print)
    print("The whole campus gathers. One line is spoken:")
    agent.ask("Agent Byte, who took the samosa tray? Show your evidence.")
    print()
    print("--- AFTER THE VERDICT: the anonymous tip arrives ---")
    agent.ask("A late clue arrives: Anonymous caller: 'I definitely saw "
              "the Gardener near the cafeteria at 13:15!' Re-open the case.")


if __name__ == "__main__":
    run_and_log(LOG, "LEVEL 4 - The Grand Accusation + anonymous tip", main)
    print("log saved:", LOG)
