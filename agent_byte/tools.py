"""Agent Byte's gadget belt - Level 1: The Toolsmith's Workshop.

Every tool is a plain Python function that reads ONLY from case_file.json.
No suspect names, times or clues are hard-coded anywhere in this file,
so the whole belt keeps working when a different case file (Case B) is swapped in.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

# The case file lives next to the package folder (project root).
CASE_FILE = Path(__file__).resolve().parent.parent / "case_file.json"


def load_case(path: str | Path | None = None) -> dict:
    """Load and return the case file as a dictionary."""
    with open(path or CASE_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------- #
# Gadget 1: search_clue
# --------------------------------------------------------------------------- #
def search_clue(keyword: str) -> dict:
    """Search the case file for clues matching a keyword.

    Use this when you need to find evidence about a topic (footprints,
    cameras, ciphers, crumbs...). The keyword is matched against each
    clue's keyword list AND its full text, ignoring upper/lower case.

    Args:
        keyword: a single word or short phrase to look for, e.g. "mud",
                 "cctv", "cipher".

    Returns:
        A dict with "matches": a list of clues (id, text, source,
        reliability). If nothing matches, a friendly "nothing found"
        message with a hint is returned instead of an empty list.
    """
    case = load_case()
    needle = keyword.strip().lower()
    matches = [
        {
            "id": c["id"],
            "text": c["text"],
            "source": c["source"],
            "reliability": c["reliability"],
        }
        for c in case["clues"]
        if needle in [k.lower() for k in c["keywords"]]
        or needle in c["text"].lower()
    ]
    if not matches:
        return {
            "matches": [],
            "message": (
                f"No clues mention '{keyword}'. Try broader words like "
                f"'camera', 'mud', 'note', 'crumbs' or ask about a suspect."
            ),
        }
    return {"matches": matches, "count": len(matches)}


# --------------------------------------------------------------------------- #
# Gadget 2: decode_message
# --------------------------------------------------------------------------- #
def decode_message(text: str, shift: int) -> dict:
    """Decode a Caesar cipher by shifting every letter BACK by `shift`.

    Use this when a clue says a note is "a Caesar cipher with shift N".
    Code does the letter arithmetic so the model never has to.

    Args:
        text:  the cipher text, e.g. "FUXPEV OHDG".
        shift: the encryption shift mentioned in the clue (3 is common).

    Returns:
        A dict with the original and the decoded plain text.
    """
    plain = []
    for ch in text:
        if ch.isalpha():
            base = ord("A") if ch.isupper() else ord("a")
            plain.append(chr((ord(ch) - base - shift) % 26 + base))
        else:
            plain.append(ch)  # keep spaces and punctuation untouched
    return {"cipher": text, "shift": shift, "decoded": "".join(plain)}


# --------------------------------------------------------------------------- #
# Gadget 3: check_alibi
# --------------------------------------------------------------------------- #
def check_alibi(suspect: str) -> dict:
    """Return where `suspect` was confirmed to be, from when until when.

    Use this when you need to know if a suspect could have been at the
    scene. Valid suspect names come from case_file.json - spelling must
    match, but upper/lower case does not.

    Args:
        suspect: the suspect's full name, e.g. "Prof. Pixel".

    Returns:
        A dict with place, confirmed_from, confirmed_until and the
        source of the record. Unknown names return a helpful message
        listing the valid suspects - never a crash.
    """
    case = load_case()
    alibis = case["alibis"]
    key = next(
        (name for name in alibis if name.lower() == suspect.strip().lower()),
        None,
    )
    if key is None:
        return {
            "error": f"Unknown suspect '{suspect}'.",
            "valid_suspects": list(alibis.keys()),
            "hint": "Use one of the exact names above.",
        }
    return {"suspect": key, **alibis[key]}


# --------------------------------------------------------------------------- #
# Gadget 4: travel_time
# --------------------------------------------------------------------------- #
def travel_time(place: str) -> dict:
    """Return the walking minutes from `place` to the scene.

    Use this to compute the earliest moment a suspect could reach the
    scene after their alibi ends: arrival = confirmed_until + travel_time.

    Args:
        place: a building name from the campus map, e.g. "Library".

    Returns:
        A dict with the place, minutes on foot and the scene name.
        Unknown places return a helpful list of valid buildings.
    """
    case = load_case()
    times = case["travel_minutes_to_scene"]
    key = next(
        (p for p in times if p.lower() == place.strip().lower()), None
    )
    if key is None:
        return {
            "error": f"Unknown place '{place}'.",
            "valid_places": list(times.keys()),
            "hint": "Pick a building from the campus map list above.",
        }
    return {
        "place": key,
        "minutes_on_foot": times[key],
        "scene": case["scene"],
    }


# --------------------------------------------------------------------------- #
# BONUS GADGET (Side Quest A): add_minutes
# --------------------------------------------------------------------------- #
def add_minutes(time_str: str, minutes: int) -> dict:
    """Add minutes to a 'HH:MM' clock time and return the new time.

    Use this for ALL clock arithmetic (earliest arrival, window checks)
    so no time is ever computed by the language model itself.

    Args:
        time_str: a 24-hour time like "13:10".
        minutes:  minutes to add (may be an int or a numeric string).

    Returns:
        A dict with the input time, minutes added and the result.
    """
    try:
        hh, mm = map(int, re.split(r"[:.]", time_str.strip()))
        extra = int(minutes)
    except (ValueError, AttributeError):
        return {
            "error": f"Cannot parse time '{time_str}' or minutes '{minutes}'. "
                     "Use HH:MM and an integer."
        }
    total = hh * 60 + mm + extra
    return {
        "from": f"{hh:02d}:{mm:02d}",
        "added_minutes": extra,
        "result": f"{(total // 60) % 24:02d}:{total % 60:02d}",
    }
