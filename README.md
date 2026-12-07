<div align="center">

<img src="assets/banner.png" alt="Agent Byte banner" width="100%">

**A detective agent that solves a cafeteria theft using tools, short-term memory, and a persistent case notebook — built from scratch on the agentic loop.**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-Gemini%202.0%20Flash-8E75B2?logo=google&logoColor=white)
![Case](https://img.shields.io/badge/Case-Samosa%20Tray%20🍛-ffd166)
![Status](https://img.shields.io/badge/Status-Case%20Closed-2ea043)
![License](https://img.shields.io/badge/License-MIT-blue)

[Quickstart](#-quickstart) · [Architecture](#-architecture) · [Gadget Belt](#-gadget-belt) · [Memory](#-memory-design) · [Trust Policy](#-trust-policy) · [Evidence](#-evidence) · [Design Card](#-agent-design-card)

</div>

---

## 🍛 The Case

It is 1:30 PM on a quiet Tuesday. The cafeteria's famous **Samosa Tray** has vanished.
The CCTV froze at 13:00, a muddy trail leads who-knows-where, and five suspects all claim
to be innocent.

Enter **Agent Byte** — a robot detective who talks brilliantly but ships with two fatal flaws:
an **empty gadget belt** (he can't check a single record) and the **memory of a goldfish**
(every turn, a brand-new robot). This project is the full upgrade: four data-driven tools,
short-term conversation memory, a persistent case notebook with retract-with-reason semantics,
and a final live accusation built from evidence — not vibes.

> **Design rule #1:** *Your agent solves the case, not you.* The final verdict must come
> from the agent calling its tools and reading its own memory.
>
> **Design rule #2:** *Zero hard-coded case facts.* Every suspect, time and clue is read
> from `case_file.json` at runtime. Swap in a new case file and the whole agent still works
> — [see Case B](#-case-b-no-code-changes).

## ✨ Features

- 🔧 **5 data-driven tools** — `search_clue`, `decode_message`, `check_alibi`, `travel_time`,
  plus a bonus `add_minutes` gadget so the LLM *never* does clock arithmetic itself
- 🧠 **Short-term memory** — sliding-window conversation buffer; the Goldfish Test sweep
  proved the smallest passing window and the trade-offs are documented
- 📓 **Long-term memory** — a JSON case notebook with `save_note` / `recall_notes` /
  `retract_note`; **notes are never deleted**, only retracted with a reason (audit trail)
- 🐟 **Red-herring handling** — the muddy footprints are saved as a *0.4-confidence
  hypothesis*, then retracted when stronger evidence lands
- 🕵️ **Source-weighted verdicts** — an explicit trust policy: sensor logs > eyewitnesses >
  anonymous tips. The late anonymous tip is weighed, logged, and does **not** overturn
  the verdict
- 🔁 **Case-B ready** — the entire belt reads one case file; a different case with a
  different culprit runs with **zero code changes**
- 🎭 **Offline mock brain** — a scripted `MockClient` drives the *same* agent loop with no
  API key or network, so every test and evidence log is reproducible

## 🚀 Quickstart

```bash
git clone https://github.com/<you>/agent-byte.git
cd agent-byte
pip install -r requirements.txt

cp .env.example .env        # paste your GEMINI_API_KEY (aistudio.google.com — free tier)

python main.py              # live chat with Agent Byte (Gemini function calling)
```

No key? Everything still runs offline:

```bash
python main.py --mock              # full investigation, scripted brain, zero network
python main.py --demo level1       # re-run any evidence demo: level1 .. level4
```

Swap in a different case (the demo-day surprise):

```bash
python main.py --case case_b.json  # a different culprit — no code changes at all
```

Example session (live mode):

```
You> Agent Byte, who took the samosa tray? Show your evidence.
[Byte] calls search_clue -> {'keyword': 'time'}
[Tool search_clue] {"matches": [{"id": "C1", "text": "Cafeteria CCTV froze at 13:00 ...
[Byte] calls decode_message -> {'text': 'FUXPEV OHDG WR D TXLHW SODFH', 'shift': 3}
[Tool decode_message] {"decoded": "CRUMBS LEAD TO A QUIET PLACE"}
...
Byte> FINAL REPORT — VERDICT: Librarian Loss. Confidence: 0.85.
```

## 🌐 Web interface

A cinematic browser UI for the same agent — suspect board, evidence locker, live tool-call
transcript and a notebook panel that updates as Byte saves and retracts notes.

```bash
python run_web.py            # then open http://127.0.0.1:8000
python run_web.py --open     # same, and opens your browser for you
python run_web.py --port 9000
python main.py --web         # equivalent, via the main entry point
python -m web_app            # also equivalent
```

- **No API key needed.** The default *Auto* brain uses Gemini if `GEMINI_API_KEY` is set in
  `.env`, otherwise falls back to the built-in offline demo brain. Pick *Gemini Live* or
  *Offline Demo* explicitly from the **Brain** dropdown.
- The **Case** dropdown switches between Case A and Case B (each case keeps its own notebook).
- Click a suspect to interrogate their alibi; use the quick buttons to solve the case, decode
  the note or show the notebook. **Export notebook** downloads the notes as JSON; **Reset**
  starts a fresh investigation.
- Each browser session gets its own notebook under `web_app/sessions/` (git-ignored). The web
  agent keeps a larger short-term window (120 messages) than the CLI's N = 8, because one
  "solve the case" turn is ~50 messages of tool traffic.
- The server is Python standard library only — no extra install beyond `requirements.txt`.

## 🧭 Architecture

```mermaid
flowchart TD
    Q[💬 User question] --> B{{🧠 LLM brain<br/>THINK: reply or act?}}
    B -->|general knowledge| A[💬 Answer directly<br/>no tool needed]
    B -->|needs a fact| T[🔧 Gadget belt]
    STM[🗨️ Short-term memory<br/>last N = 8 messages] -.-> B
    NB[📓 Case notebook<br/>case_notebook.json<br/>survives restarts] -.-> B
    T -->|observe result| B
    B -->|important finding| NB
    B -->|final| R[📄 Final report<br/>verdict · trail · doubts]
```

The loop is deliberately small: **think → act → observe → remember → report**. One loop,
one belt, one notebook — every line explainable.

## 🔧 Gadget Belt

| Tool | Job | Why the LLM can't do it alone |
|---|---|---|
| `search_clue(keyword)` | Clues matching a keyword (keyword list + full text, case-insensitive) | The model has never seen your case file |
| `decode_message(text, shift)` | Caesar shift decode, letter by letter | LLMs slip on character-level ciphers; code does not |
| `check_alibi(suspect)` | Where/when a suspect was confirmed, with source | Private records live outside the model |
| `travel_time(place)` | Walking minutes from a building to the scene | Map data lives in the file |
| `add_minutes(time, minutes)` ⭐ *bonus gadget* | **All** clock arithmetic | Never trust an LLM with 13:10 + 8 |

Bad input never crashes the agent: an unknown suspect gets a friendly reply listing the
valid names, and the notebook tools validate kinds and ids the same way.

Tool descriptions are written as contracts — *when to use it, what it returns, what the
arguments mean* — because **the description is the API the LLM actually reads**. When a
tool gets picked wrongly, the first fix is the docstring, not the code.

## 🧠 Memory design

| | Short-term (`ConversationBuffer`) | Long-term (`CaseNotebook`) |
|---|---|---|
| Lives in | RAM, inside the running program | `case_notebook.json` on disk |
| Lasts until | The program stops | Someone retracts or deletes the file |
| Holds | The last **N = 8** messages | Facts with source, confidence, status |

**Why N = 8?** The Goldfish Test (`python main.py --demo level2`) asks three follow-up
questions and sweeps N. The smallest passing window is **N = 4** — but one tool exchange
already costs 4 messages, so N = 4 keeps barely half a turn. N = 8 is the cheapest buffer
that survives a full tool-using exchange. Trade-off, stated honestly: tokens, cost and
latency grow with N, and anything older falls out — that is exactly what the notebook
is for. Keeping everything forever would bloat every call and eventually overflow the
context window.

**Notebook rules** (enforced in the system prompt):

1. On startup, active notes are injected into context.
2. After every important finding → `save_note` with **source and confidence**.
3. Before calling a tool → `recall_notes`; if the fact is known, don't re-lookup.
4. **Never delete.** When evidence changes → `retract_note(id, reason)`. Audit trail.

Notebook schema:

```json
{
  "id": 7,
  "kind": "clue",            // clue | suspect_status | hypothesis
  "text": "Chef Tensor ruled out: in Kitchen until 13:35",
  "source": "Steam-room camera",
  "confidence": 0.95,
  "status": "active",        // active | retracted
  "retract_reason": null,
  "timestamp": "2026-11-29T12:00:00"
}
```

## ⚖️ Trust policy

Evidence is weighed by source reliability, stated up front:

1. **Sensor/camera logs and physical evidence** — CCTV, sprinkler controllers, gate scans, forensics.
2. **Identified eyewitnesses** — medium weight.
3. **Anonymous tips** — lowest weight: no identity, no corroboration.

Applied twice in the case: the muddy footprints (medium-reliability swab) were saved as a
**0.4 hypothesis** and retracted when the high-reliability sprinkler log confirmed the
Gardener; the anonymous "Gardener at 13:15" tip (0.2) was logged as unverified and did
**not** overturn the verdict, because it contradicts a machine log. The note stays
unretracted so the case can be reopened if it is ever corroborated.

## 📁 Project structure

```
agent-byte/
├── agent_byte/             # the agent package
│   ├── tools.py            # the gadget belt (reads case_file.json only)
│   ├── memory.py           # ConversationBuffer (short-term)
│   ├── notebook.py         # CaseNotebook (long-term, retract-not-delete)
│   ├── llm.py              # GeminiClient + offline MockClient
│   └── agent.py            # the loop: think → act → observe → remember → report
├── web_app/                # browser interface (stdlib HTTP server)
│   ├── server.py           # routes, sessions, transcript → UI events
│   ├── offline_brain.py    # keyword-driven offline brain (no API key needed)
│   ├── templates/index.html
│   └── static/             # app.js + styles.css
├── demos/                  # evidence-generating scripts (levels 1–4)
├── docs/
│   ├── evidence_logs/      # before/after transcripts for every level
│   └── notebook_snapshots/ # case_notebook.json before/after the retraction
├── assets/                 # banner + design card images
├── main.py                 # one-command entry point (CLI, demos, --web)
├── run_web.py              # start the web interface
├── case_file.json          # the case (swap me for Case B)
├── case_b.json             # a different case: different culprit, zero code changes
└── case_notebook.json      # the persistent notebook (generated at runtime)
```

## 🔬 Evidence

All logs were generated by running the demos — no hand-editing. Reproduce any of them:

```bash
python main.py --demo level1   # tools alone + tool vs no-tool proof
python main.py --demo level2   # Goldfish Test: before/after + N sweep
python main.py --demo level3   # Restart Test + red-herring retraction
python main.py --demo level4   # Grand Accusation + anonymous tip
```

| Level | Proof | Log |
|---|---|---|
| 1 | Tools pass unit tests; agent decodes the note **via tools**; "What is a Caesar cipher?" answered with **0 tool calls** | [`docs/evidence_logs/level1_tools.log`](docs/evidence_logs/level1_tools.log) |
| 2 | Goldfish before/after; smallest passing **N = 4**, chosen **N = 8**, trade-off stated | [`docs/evidence_logs/level2_goldfish.log`](docs/evidence_logs/level2_goldfish.log) |
| 3 | **Restart test passes — 0 repeated tool calls**; herring retracted *with reason*, never deleted | [`docs/evidence_logs/level3_notebook.log`](docs/evidence_logs/level3_notebook.log) |
| 4 | Final report table (all 5 suspects ruled in/out), verdict + confidence, trail, doubts; tip weighed | [`docs/evidence_logs/level4_accusation.log`](docs/evidence_logs/level4_accusation.log) |

## 🧩 Case B: no code changes

`case_b.json` modifies alibis and adds a clue. Run the belt against it and the culprit
**flips to Janitor Epoch** — free at 13:05, 4-minute walk, earliest arrival **13:09**,
inside the window — while Librarian Loss (now confirmed until 13:25) is ruled out.
Same code, same prompts, same memory; only the data changed.

## 🃏 Agent Design Card

The full one-page design: loop diagram, gadget belt, memory design, trust policy, and the
one thing I would improve next.

<img src="assets/design_card.png" alt="Agent Byte design card" width="70%">
=======
<img width="729" height="1013" alt="image" src="https://github.com/user-attachments/assets/09d0a7aa-265d-4046-bce6-410f30a2947e" />


## 🔭 Roadmap — the one thing I would improve

When the short-term buffer evicts old turns, their content is lost unless it was saved to
the notebook. Next iteration: **auto-summarize evicted STM turns into the notebook**, so
nothing slips between the two memory layers. Everything else is deliberate: no RAG, no
vector DB, no multi-agent sprawl — this case needed a magnifier, not a fingerprint lab.

## 🛠️ Development notes

- **LLM:** Google Gemini 2.0 Flash via the `google-genai` SDK (function calling).
- **Offline brain:** `MockClient` — a scripted planner that drives the *same* agent loop
  with no network, so tests and evidence logs are reproducible without a key. Only the
  brain is scripted; tools, memory and the loop are identical.
- **AI assistance:** an AI coding assistant (Kimi) helped draft and debug the code. Every
  line was read, the design decisions (memory size, trust policy, tool descriptions) are
  mine, and all case facts come from `case_file.json` at runtime — nothing is hard-coded.

## 📜 License

MIT — take the belt, build your own detective.
