"""Agent Byte - one-command entry point.

Usage:
    python main.py                     interactive chat with Gemini (needs .env)
    python main.py --mock              offline: runs the full investigation
                                       with the scripted brain (no key needed)
    python main.py --demo level1       re-run one evidence demo (level1..4)
    python main.py --case case_b.json  point at a different case file (Case B)
    python main.py --web               launch the web interface (same as run_web.py)
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import agent_byte.tools as T  # noqa: E402


def run_demos(level: str | None) -> None:
    demos = {
        "level1": "level1_tools.py", "level2": "level2_goldfish.py",
        "level3": "level3_notebook.py", "level4": "level4_accusation.py",
    }
    picks = [level] if level else list(demos)
    for key in picks:
        print(f"\n>>> running demo {key}\n")
        subprocess.run([sys.executable, str(ROOT / "demos" / demos[key])])


def offline_run() -> None:
    """No API key? The scripted brain walks the same real agent loop."""
    print("OFFLINE MODE (mock brain) - running the full investigation\n")
    run_demos("level4")
    print("\nTip: set GEMINI_API_KEY in .env for the live version.")


def interactive(case_path: str | None) -> None:
    if case_path:
        T.CASE_FILE = Path(case_path).resolve()
        print(f"[case file swapped] -> {T.CASE_FILE}")
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from agent_byte.agent import AgentByte
    from agent_byte.llm import GeminiClient
    from agent_byte.notebook import CaseNotebook

    agent = AgentByte(GeminiClient(), CaseNotebook(), log=print)
    print("Agent Byte at your service. Type 'quit' to exit.\n")
    while True:
        try:
            q = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if q.lower() in ("quit", "exit"):
            break
        if q:
            print(f"Byte> {agent.ask(q)}\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Agent Byte - detective agent")
    ap.add_argument("--mock", action="store_true", help="offline scripted brain")
    ap.add_argument("--demo", choices=["level1", "level2", "level3", "level4"])
    ap.add_argument("--case", help="path to a different case_file.json (Case B)")
    ap.add_argument("--web", action="store_true", help="launch the web interface")
    ap.add_argument("--port", type=int, default=8000, help="port for --web (default 8000)")
    args = ap.parse_args()
    if args.web:
        from web_app.server import run
        run(port=args.port, open_browser=True)
    elif args.demo:
        run_demos(args.demo)
    elif args.mock:
        offline_run()
    else:
        interactive(args.case)
