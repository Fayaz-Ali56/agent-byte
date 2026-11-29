"""Agent Byte's case notebook - Level 3: long-term memory.

Notes survive restarts because they live in a JSON file on disk.
Detectives never delete: when evidence changes, a note is RETRACTED
with a reason, keeping a full audit trail.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

NOTEBOOK_FILE = Path(__file__).resolve().parent.parent / "case_notebook.json"

VALID_KINDS = ("clue", "suspect_status", "hypothesis")


class CaseNotebook:
    """A persistent notebook of case notes with retract-with-reason."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else NOTEBOOK_FILE
        self.notes: list[dict] = []
        self._next_id = 1
        self._load()

    # -------------------------------------------------------------- #
    # persistence
    # -------------------------------------------------------------- #
    def _load(self) -> None:
        if self.path.exists():
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.notes = data.get("notes", [])
            ids = [n["id"] for n in self.notes]
            self._next_id = (max(ids) + 1) if ids else 1

    def _save(self) -> None:
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"notes": self.notes}, f, indent=2, ensure_ascii=False)

    # -------------------------------------------------------------- #
    # the three memory tools
    # -------------------------------------------------------------- #
    def save_note(
        self,
        kind: str,
        text: str,
        source: str = "Agent Byte",
        confidence: float = 0.5,
    ) -> dict:
        """Save a new note. kind: clue | suspect_status | hypothesis.

        Hypotheses (like the muddy-footprint hunch) should be saved
        with MODEST confidence; confirmed facts with high confidence.
        """
        if kind not in VALID_KINDS:
            return {"error": f"kind must be one of {VALID_KINDS}"}
        note = {
            "id": self._next_id,
            "kind": kind,
            "text": text,
            "source": source,
            "confidence": round(float(confidence), 2),
            "status": "active",
            "retract_reason": None,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        }
        self._next_id += 1
        self.notes.append(note)
        self._save()
        return {"saved": note}

    def recall_notes(self, kind: str | None = None, keyword: str | None = None) -> dict:
        """Recall ACTIVE notes, optionally filtered by kind and/or keyword."""
        out = [
            n for n in self.notes
            if n["status"] == "active"
            and (kind is None or n["kind"] == kind)
            and (keyword is None or keyword.lower() in n["text"].lower())
        ]
        return {"notes": out, "count": len(out)}

    def retract_note(self, note_id: int, reason: str) -> dict:
        """Mark a note retracted with a reason. The note is NEVER deleted."""
        for n in self.notes:
            if n["id"] == int(note_id):
                if n["status"] == "retracted":
                    return {"warning": f"Note {note_id} already retracted."}
                n["status"] = "retracted"
                n["retract_reason"] = reason
                self._save()
                return {"retracted": n}
        return {"error": f"No note with id {note_id}."}

    def active_summary(self) -> list[dict]:
        """Compact view of active notes, injected into context at startup."""
        return [
            {k: n[k] for k in ("id", "kind", "text", "confidence", "source")}
            for n in self.notes if n["status"] == "active"
        ]
