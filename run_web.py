"""Start the Agent Byte web interface.

    python run_web.py                  -> http://127.0.0.1:8000
    python run_web.py --port 9000      -> pick another port
    python run_web.py --open           -> also open your browser

Works with NO API key (offline demo brain). Put GEMINI_API_KEY in .env
to use the live Gemini brain from the "Brain" dropdown.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from web_app.server import run  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Agent Byte web interface")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--open", action="store_true", help="open the browser automatically")
    args = ap.parse_args()
    run(args.host, args.port, open_browser=args.open)
