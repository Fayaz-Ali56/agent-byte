"""Level 3 evidence: the case notebook, the red-herring retraction, and the
Restart Test. Output -> evidence_logs/level3_notebook.log plus notebook
snapshots in notebook_snapshots/.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _helpers import ROOT, run_and_log  # noqa: E402

from agent_byte.agent import AgentByte  # noqa: E402
from agent_byte.llm import MockClient  # noqa: E402
from agent_byte.notebook import CaseNotebook  # noqa: E402

LOG = ROOT / "evidence_logs" / "level3_notebook.log"
NB_PATH = ROOT / "case_notebook.json"
SNAP_DIR = ROOT / "notebook_snapshots"


def snapshot(tag: str) -> None:
    SNAP_DIR.mkdir(exist_ok=True)
    shutil.copy(NB_PATH, SNAP_DIR / f"case_notebook_{tag}.json")


def find_saved_note_id(messages: list[dict], needle: str) -> int:
    for m in reversed(messages):
        if m["role"] == "tool" and '"saved"' in m["content"] and needle in m["content"]:
            return json.loads(m["content"])["saved"]["id"]
    return -1


def main() -> None:
    if NB_PATH.exists():
        NB_PATH.unlink()

    # ------------------------- RUN 1 (investigate + retract) ------------ #
    print("RUN 1 - investigate, fall for the red herring, then retract it")
    print("-" * 72)
    nb = CaseNotebook(NB_PATH)

    def save_herring(messages):
        return {"tool": "save_note", "args": {
            "kind": "hypothesis",
            "text": "RED HERRING HYPOTHESIS: muddy garden-style footprints "
                    "beside the counter suggest Gardener Gradient.",
            "source": "Forensic swab (clue C2, medium reliability)",
            "confidence": 0.4}}

    def snap_before(messages):
        snapshot("before_retraction")     # notebook state: herring ACTIVE
        return {"tool": "check_alibi", "args": {"suspect": "Gardener Gradient"}}

    def retract_herring(messages):
        nid = find_saved_note_id(messages, "RED HERRING")
        return {"tool": "retract_note", "args": {
            "note_id": nid,
            "reason": "Sprinkler controller log (C5, high reliability) "
                      "confirms the Gardener watered the garden continuously "
                      "until 13:28, and his alibi confirms him there. The "
                      "footprints are loam soil anyone could track in; the "
                      "physical evidence outranks a hunch."}}

    def rule_out_gardener(messages):
        return {"tool": "save_note", "args": {
            "kind": "suspect_status",
            "text": "Gardener Gradient RULED OUT: sprinkler log + alibi "
                    "confirm the Garden until 13:28; +5 min walk = earliest "
                    "13:33, after the window.",
            "source": "Sprinkler controller log (C5)", "confidence": 0.95}}

    def rule_out_chef(messages):
        return {"tool": "save_note", "args": {
            "kind": "suspect_status",
            "text": "Chef Tensor RULED OUT: confirmed in Kitchen until "
                    "13:35; +2 min walk = earliest 13:37, after the window.",
            "source": "Steam-room camera (C6)", "confidence": 0.95}}

    def rule_out_pixel(messages):
        return {"tool": "save_note", "args": {
            "kind": "suspect_status",
            "text": "Prof. Pixel RULED OUT: confirmed in Lecture Hall B "
                    "until 13:45; +10 min walk = earliest 13:55, after the "
                    "window.",
            "source": "Class camera + QR log (C7)", "confidence": 0.95}}

    brain1 = MockClient([
        {"tool": "recall_notes", "args": {}},               # habit: check first
        {"tool": "search_clue", "args": {"keyword": "footprints"}},
        {"fn": save_herring},
        {"fn": snap_before},
        {"tool": "search_clue", "args": {"keyword": "sprinkler"}},
        {"fn": retract_herring},
        {"fn": rule_out_gardener},
        {"tool": "check_alibi", "args": {"suspect": "Chef Tensor"}},
        {"fn": rule_out_chef},
        {"tool": "check_alibi", "args": {"suspect": "Prof. Pixel"}},
        {"fn": rule_out_pixel},
        {"text": "Three suspects ruled out so far: Prof. Pixel, Chef "
                 "Tensor and Gardener Gradient. The footprints were a red "
                 "herring - hypothesis retracted with reason, not deleted. "
                 "Notebook saved to disk; shutting down for the night."},
    ])
    agent = AgentByte(brain1, nb, log=print)
    agent.ask("Investigate the muddy footprints and rule out whoever you can.")
    snapshot("after_retraction")

    # ------------------------- RUN 2 (restart test) --------------------- #
    print()
    print("RUN 2 - brand-new process, notebook loaded from disk")
    print("-" * 72)
    nb2 = CaseNotebook(NB_PATH)          # same file, fresh process

    def summarise(messages):
        # the brain grounds its answer ONLY in recalled notes
        recall = [json.loads(m["content"]) for m in reversed(messages)
                  if m["role"] == "tool" and '"notes"' in m["content"]][0]
        lines = [f"- {n['text']} (conf {n['confidence']}, {n['source']})"
                 for n in recall["notes"]]
        return {"text": "Picking up from the notebook: three suspects are "
                        "already ruled out -\n" + "\n".join(lines) +
                "\nNext step: check the remaining two (Janitor Epoch, "
                "Librarian Loss) against the 13:00-13:30 window. No old "
                "tool calls repeated - everything above came from disk."}

    brain2 = MockClient([
        {"tool": "recall_notes", "args": {}},               # memory first!
        {"fn": summarise},
    ])
    agent2 = AgentByte(brain2, nb2, log=print)
    agent2.ask("Where did we leave off?")
    repeated = sum(1 for m in agent2.buffer.messages if m["role"] == "tool"
                   and "check_alibi" in m["content"])
    print(f"[proof] case-tool calls repeated after restart: {repeated}")


if __name__ == "__main__":
    run_and_log(LOG, "LEVEL 3 - The Case Notebook (Restart Test + red herring)", main)
    print("log saved:", LOG)
