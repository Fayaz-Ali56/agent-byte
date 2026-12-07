"""Local web server for Agent Byte — stdlib only, no Flask/FastAPI required."""
from __future__ import annotations

import json
import mimetypes
import ast
import os
import shutil
import sys
import threading
import uuid
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from agent_byte import tools as T
from agent_byte.agent import AgentByte
from agent_byte.llm import GeminiClient
from agent_byte.notebook import CaseNotebook

from .offline_brain import WebMockBrain


ROOT = Path(__file__).resolve().parents[1]
SESSIONS_DIR = ROOT / "web_app" / "sessions"
ALLOWED_CASES = ("case_file.json", "case_b.json")

# The CLI keeps N = 8 messages (the Goldfish-test design choice). One web
# "solve the case" turn is ~50 messages of tool traffic, so the web agent
# gets a bigger window; the notebook still does the real long-term remembering.
WEB_MEMORY_SIZE = 120


@dataclass
class TranscriptCollector:
    """Turn AgentByte's human log lines into structured UI events."""
    events: list[dict] = field(default_factory=list)

    def __call__(self, line: str) -> None:
        clean = line.strip()
        if not clean:
            return

        if clean.startswith("[You] "):
            self.events.append({
                "type": "user",
                "text": clean[len("[You] "):],
            })
            return

        if clean.startswith("[Byte] calls "):
            body = clean[len("[Byte] calls "):]
            if " -> " in body:
                name, raw_args = body.split(" -> ", 1)
                try:
                    args = json.loads(raw_args)
                except json.JSONDecodeError:
                    try:
                        args = ast.literal_eval(raw_args)
                    except (ValueError, SyntaxError):
                        args = {"raw": raw_args}
                self.events.append({
                    "type": "tool_call",
                    "name": name.strip(),
                    "arguments": args,
                })
            return

        if clean.startswith("[Tool "):
            try:
                end = clean.index("]")
                name = clean[len("[Tool "):end]
                payload = clean[end + 2:]
            except ValueError:
                name, payload = "tool", clean
            try:
                result = json.loads(payload)
            except json.JSONDecodeError:
                result = {"raw": payload}
            self.events.append({
                "type": "tool_result",
                "name": name.strip(),
                "result": result,
            })
            return

        if clean.startswith("[Byte] "):
            self.events.append({
                "type": "answer",
                "text": clean[len("[Byte] "):],
            })


@dataclass
class AgentSession:
    id: str
    case_file: str = "case_file.json"
    mode: str = "auto"
    collector: TranscriptCollector = field(default_factory=TranscriptCollector)
    notebook_path: Path | None = None
    agent: AgentByte | None = None
    brain_label: str = "offline"
    notice: str | None = None

    def __post_init__(self):
        if self.notebook_path is None:
            self.notebook_path = SESSIONS_DIR / self.id / "case_notebook.json"
            self.notebook_path.parent.mkdir(parents=True, exist_ok=True)


class AgentWebApp:
    """HTTP routes plus serialized access to one in-process Agent Byte."""

    def __init__(self, root: Path = ROOT):
        self.root = Path(root)
        self.sessions: dict[str, AgentSession] = {}
        self.lock = threading.Lock()
        self._load_dotenv()

    # ------------------------------------------------------------------ #
    # session + agent lifecycle
    # ------------------------------------------------------------------ #
    @staticmethod
    def _load_dotenv() -> None:
        env = ROOT / ".env"
        if not env.exists():
            return
        try:
            from dotenv import load_dotenv
            load_dotenv(env)
        except Exception:
            for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    key, value = line.split("=", 1)
                    os.environ.setdefault(key.strip(), value.strip().strip('"\''))

    def get_session(self, session_id: str | None, case_file: str, mode: str) -> AgentSession:
        if case_file not in ALLOWED_CASES:
            raise ValueError(f"case_file must be one of: {', '.join(ALLOWED_CASES)}")
        if mode not in ("auto", "gemini", "offline"):
            raise ValueError("mode must be auto, gemini or offline")

        session_id = (session_id or "").strip() or uuid.uuid4().hex[:12]
        session = self.sessions.get(session_id)
        if session is None:
            session = AgentSession(id=session_id, case_file=case_file, mode=mode)
            self.sessions[session_id] = session

        stale = (session.case_file != case_file or session.mode != mode or session.agent is None)
        if stale:
            session.case_file = case_file
            session.mode = mode
            session.collector = TranscriptCollector()
            session.notice = None
            case_path = (self.root / case_file).resolve()
            T.CASE_FILE = case_path
            # one notebook per case, so Case A notes never leak into Case B
            session.notebook_path = (SESSIONS_DIR / session.id
                                     / f"{Path(case_file).stem}_notebook.json")
            session.notebook_path.parent.mkdir(parents=True, exist_ok=True)
            notebook = CaseNotebook(session.notebook_path)
            brain, label, notice = self._make_brain(mode, case_path)
            session.brain_label = label
            session.notice = notice
            session.agent = AgentByte(brain, notebook, memory_size=WEB_MEMORY_SIZE,
                                      log=session.collector)
        return session

    def _make_brain(self, mode: str, case_path: Path):
        if mode in ("auto", "gemini"):
            try:
                return GeminiClient(), "Gemini 2.0 Flash", None
            except Exception as exc:
                if mode == "gemini":
                    raise RuntimeError(
                        "Gemini mode needs google-genai and GEMINI_API_KEY. "
                        f"Details: {exc}"
                    ) from exc
                return (
                    WebMockBrain(case_path),
                    "Offline mock brain",
                    "No usable Gemini key found, so I started the built-in offline demo brain.",
                )
        return WebMockBrain(case_path), "Offline mock brain", None

    # ------------------------------------------------------------------ #
    # notebook helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _note_key(note: dict) -> tuple:
        return note.get("id"), note.get("status"), note.get("retract_reason")

    def notebook_payload(self, session: AgentSession) -> dict:
        notes = session.agent.notebook.notes if session.agent else []
        active = [n for n in notes if n.get("status") == "active"]
        retracted = [n for n in notes if n.get("status") == "retracted"]
        return {
            "notes": list(reversed(notes)),
            "active_count": len(active),
            "retracted_count": len(retracted),
            "average_confidence": round(sum(float(n.get("confidence", 0)) for n in active) / len(active), 2) if active else 0,
        }

    # ------------------------------------------------------------------ #
    # HTTP handlers
    # ------------------------------------------------------------------ #
    def handle_get(self, handler: BaseHTTPRequestHandler, path: str, query: dict[str, list[str]]) -> None:
        try:
            self._handle_get(handler, path, query)
        except (ValueError, RuntimeError) as exc:
            self._send_json(handler, {"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:  # never drop the connection silently
            self._send_json(handler, {"error": f"{type(exc).__name__}: {exc}"},
                            HTTPStatus.INTERNAL_SERVER_ERROR)

    def _handle_get(self, handler: BaseHTTPRequestHandler, path: str, query: dict[str, list[str]]) -> None:
        if path == "/":
            self._send_file(handler, ROOT / "web_app" / "templates" / "index.html")
            return
        if path.startswith("/static/"):
            safe = Path(path.removeprefix("/static/")).name
            self._send_file(handler, ROOT / "web_app" / "static" / safe)
            return
        if path == "/api/state":
            case_file = query.get("case", ["case_file.json"])[0]
            mode = query.get("mode", ["auto"])[0]
            session_id = query.get("session_id", [None])[0]
            with self.lock:
                session = self.get_session(session_id, case_file, mode)
                payload = self._state_payload(session)
            self._send_json(handler, payload)
            return
        if path == "/api/export":
            session_id = query.get("session_id", [""])[0]
            with self.lock:
                session = self.sessions.get(session_id)
                data = {"notes": session.agent.notebook.notes} if session and session.agent else {"notes": []}
            self._send_json(handler, data, headers={
                "Content-Disposition": 'attachment; filename="case_notebook.json"'
            })
            return
        if path == "/healthz":
            self._send_json(handler, {"ok": True, "service": "Agent Byte Web"})
            return
        self._send_json(handler, {"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def handle_post(self, handler: BaseHTTPRequestHandler, path: str, body: bytes) -> None:
        try:
            self._handle_post(handler, path, body)
        except (ValueError, RuntimeError) as exc:
            self._send_json(handler, {"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_json(handler, {"error": f"{type(exc).__name__}: {exc}"},
                            HTTPStatus.INTERNAL_SERVER_ERROR)

    def _handle_post(self, handler: BaseHTTPRequestHandler, path: str, body: bytes) -> None:
        try:
            payload = json.loads(body.decode("utf-8")) if body else {}
        except json.JSONDecodeError:
            self._send_json(handler, {"error": "Invalid JSON body"}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/chat":
            try:
                response = self.chat(payload)
            except (ValueError, RuntimeError) as exc:
                self._send_json(handler, {"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json(handler, {"error": f"{type(exc).__name__}: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
            else:
                self._send_json(handler, response)
            return

        if path == "/api/reset":
            session_id = str(payload.get("session_id", ""))
            case_file = str(payload.get("case_file", "case_file.json"))
            mode = str(payload.get("mode", "auto"))
            with self.lock:
                old = self.sessions.pop(session_id, None)
                if old:
                    shutil.rmtree(SESSIONS_DIR / old.id, ignore_errors=True)
                session = self.get_session(None, case_file, mode)
                state = self._state_payload(session)
            self._send_json(handler, state)
            return

        self._send_json(handler, {"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def chat(self, payload: dict) -> dict:
        message = str(payload.get("message", "")).strip()
        if not message:
            raise ValueError("message is required")
        if len(message) > 4000:
            raise ValueError("message is too long (max 4000 characters)")

        session_id = str(payload.get("session_id", ""))
        case_file = str(payload.get("case_file", "case_file.json"))
        mode = str(payload.get("mode", "auto"))

        with self.lock:
            session = self.get_session(session_id, case_file, mode)
            # tools read a module-level case path, so re-point it for this session
            T.CASE_FILE = (self.root / session.case_file).resolve()
            before = [self._note_key(n) for n in session.agent.notebook.notes]
            answer = session.agent.ask(message, max_steps=80)
            after_notes = session.agent.notebook.notes
            after = [self._note_key(n) for n in after_notes]
            added = [n for n, key in zip(after_notes, after) if key not in before]
            changed = [n for n, old_key, new_key in zip(after_notes, before, after) if old_key != new_key]
            retracted = [n for n in changed if n.get("status") == "retracted"]

            return {
                "session_id": session.id,
                "answer": answer,
                "events": session.collector.events,
                "notebook": self.notebook_payload(session),
                "notebook_updates": {
                    "added": list(reversed(added)),
                    "retracted": list(reversed(retracted)),
                },
                "state": self._state_payload(session),
            }

    def _state_payload(self, session: AgentSession) -> dict:
        case_path = self.root / session.case_file
        case = json.loads(case_path.read_text(encoding="utf-8"))
        return {
            "session_id": session.id,
            "case_file": session.case_file,
            "mode": session.mode,
            "brain": session.brain_label,
            "notice": session.notice,
            "case_files": list(ALLOWED_CASES),
            "case": case,
            "notebook": self.notebook_payload(session),
            "events": session.collector.events,
            "server": {
                "python": sys.version.split()[0],
                "root": str(self.root),
                "gemini_key_present": bool(os.getenv("GEMINI_API_KEY")),
            },
        }

    # ------------------------------------------------------------------ #
    # response helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _send_json(handler: BaseHTTPRequestHandler, payload: dict, status: HTTPStatus = HTTPStatus.OK, headers: dict | None = None) -> None:
        data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            handler.send_header(key, value)
        handler.end_headers()
        handler.wfile.write(data)

    @staticmethod
    def _send_file(handler: BaseHTTPRequestHandler, path: Path) -> None:
        if not path.exists() or not path.is_file():
            AgentWebApp._send_json(handler, {"error": "File not found"}, HTTPStatus.NOT_FOUND)
            return
        data = path.read_bytes()
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix == ".js":
            ctype = "text/javascript; charset=utf-8"
        elif path.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif path.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        handler.send_response(HTTPStatus.OK)
        handler.send_header("Content-Type", ctype)
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Cache-Control", "no-cache")
        handler.end_headers()
        handler.wfile.write(data)


class AgentRequestHandler(BaseHTTPRequestHandler):
    server_version = "AgentByteWeb/1.0"

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        self.server.app.handle_get(self, parsed.path, query)

    def do_POST(self):
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else b""
        self.server.app.handle_post(self, parsed.path, body)

    def do_OPTIONS(self):
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def log_message(self, fmt, *args):
        # Keep the terminal clean during a live demo; errors still surface in responses.
        return


def run(host: str = "127.0.0.1", port: int = 8000, open_browser: bool = False) -> None:
    app = AgentWebApp(ROOT)
    try:
        server = ThreadingHTTPServer((host, port), AgentRequestHandler)
    except OSError as exc:
        raise SystemExit(
            f"Could not start on {host}:{port} ({exc}). "
            f"Is it already running? Try another port: python run_web.py --port {port + 1}"
        ) from exc
    server.app = app
    url = f"http://{host}:{port}"
    print("Agent Byte Web Interface")
    print(f"Serving on  {url}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        import webbrowser
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        server.server_close()
