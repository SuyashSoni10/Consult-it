# Postop

A voice recovery helpline for patients who have gone home from hospital. Patients (or their
family) call in, identify themselves with their patient ID, ask questions about their
recovery and report how they are doing. The agent answers from the patient's own care plan,
records symptoms and medicine doses, and alerts the care team when a warning sign appears.
Doctors read every transcript, reading and alert in a web app.

This is a **prototype**: the 20 care plans were extracted from public patient leaflets and
have not been clinically reviewed, and plans are used as drafts without an approval step.

## How it fits together

```
caller ── phone/Gnani STT ──▶ POST /voice/calls/{id}/turns ──▶ CallService ──▶ LangChain agent (LLM)
        ◀── Gnani TTS ─────── { reply, end_call, transfer_to } ◀──────────────┘   │ tools
                                                                                  ▼
                                    record_observations ─▶ rule engine (deterministic triage)
                                    record_medication_dose, log_unanswered_question,
                                    raise_concern, end_call               ─▶ Postgres (Neon)
doctor ── browser ──▶ /  /patients/{code}  /calls/{id}  (transcripts, readings, alerts)
```

| Folder | What it holds |
|---|---|
| `app/care_plans/` | Pydantic schema for care plans, vocabulary, sources; validation |
| `app/agent/` | The voice agent: prompt renderer, rule engine, tools, call service |
| `app/api/` | FastAPI routers: `/voice` (speech layer), `/api` (JSON), HTML pages |
| `app/db/` | SQLAlchemy models, repositories, seed and demo loaders |
| `data/` | The 20 care plans, vocabulary and source registry (JSON) |
| `migrations/` | Alembic migrations, including the database safety triggers |

### Safety design

- **Urgency is decided in code.** The agent records what the caller says as readings
  (`record_observations`); `app/agent/rules.py` evaluates every warning-sign rule's exact
  thresholds against them. The model never decides whether a symptom is fine.
- **Emergency instructions are spoken word for word.** When a rule marked emergency (or
  speak-verbatim) matches, middleware ends the turn with the plan's script plus the number to
  call, before the model can paraphrase it. Each such script is said once per call.
- **A symptom can't slip past the rules.** If the caller mentions a symptom and the model
  answers without recording it, that answer is discarded and the model is sent back once to
  record it first (`require_symptom_recording` middleware).
- **Replies are cleaned for speech**: reasoning text, markdown, lists and symbols are removed.
- **Every alert is stored** as an escalation for the doctors' dashboard.
- **When the system can't help** (no API, unknown patient, unclear speech), it says so and
  gives the emergency number instead of guessing.
- Transcripts are append-only (database trigger).

## Model

The agent runs on Groq with `openai/gpt-oss-120b` by default (`LLM_PROVIDER=groq`). Claude is
also supported (`LLM_PROVIDER=anthropic`). The safety rules above live in code, so they hold
whichever model is used.

Each turn sends the patient's whole care plan (about 3–6k tokens), and a turn that records
something makes two model calls. Groq's free tier allows 8,000 tokens per minute for
gpt-oss-120b, which is roughly one turn a minute, so live calls need a paid tier.

## Run with Docker (no keys needed)

```bash
docker compose up --build
```

Open http://localhost:8000. The stack brings its own Postgres 18, creates the tables, loads
the 20 care plans and the demo patients, and serves the app; nothing else is needed. Without
`GROQ_API_KEY` the agent replies that it is not set up yet, and without `GNANI_API_KEY` the
simulator uses text or browser speech; each page shows a notice for missing keys. To enable
them, put the keys in a `.env` file next to `docker-compose.yml` (see `.env.example`).
Use `APP_PORT=8080 docker compose up` if port 8000 is taken.

## Running it locally

```bash
cp .env.example .env            # then fill in DATABASE_URL and GROQ_API_KEY
uv sync
uv run alembic upgrade head     # create / update tables
uv run python -m app.db.seed    # load conditions, sources, vocabulary and the 20 plans
uv run python -m app.db.demo    # four demo patients (re-run to move their dates to today)
uv run fastapi dev              # http://127.0.0.1:8000
```

- `http://127.0.0.1:8000/` doctors' dashboard: alerts, patients, recent calls
- `http://127.0.0.1:8000/simulator` try a call in the browser (type, or speak in Chrome)
- `http://127.0.0.1:8000/docs` API reference

Demo patients: `PT-20481` Asha Verma (caesarean, day 6, Hindi), `PT-30001` Rahul Singh
(dengue, day 4 of fever, Hindi), `PT-30002` Meera Iyer (knee replacement, day 9),
`PT-30003` Vikram Rao (heart attack, 5 days after discharge).

Checks: `uv run pytest -q`, `uvx ruff check app tests migrations`,
`uv run python -m app.care_plans --sources-root "$SOURCES_ROOT"` (validates every plan and
checks every quoted source line against the PDFs).

## Speech (Gnani Vachana)

Set `GNANI_API_KEY`. `app/speech/gnani.py` wraps Gnani speech-to-text (`prisma`) and
text-to-speech (`timbre-v2.5`; voices `Nalini` for Hindi, `Kaveri` for English, set in
`.env`). Endpoints:

- `POST /voice/calls/{id}/audio`: a WAV utterance in, then speech-to-text, the agent and
  text-to-speech; returns the transcript, the reply and the reply audio (base64 WAV).
- `POST /voice/speak`: text in, WAV out.

The simulator uses these when "Gnani" speech is selected (click the mic, speak, click again).
Gnani provides speech only, not the phone line. A telephony provider (e.g. Exotel or Plivo)
is still needed to bridge real calls; Gnani's streaming speech-to-text accepts the 8 kHz
audio that phone lines carry.

## Connecting a phone line

The speech layer owns the phone line, speech-to-text and text-to-speech; this service only
sees text. Per call:

1. `POST /voice/calls` with `{"caller_number": "+91…", "provider": "gnani", "provider_call_id": "…"}`
   (outbound check-ins: `{"direction": "outbound", "patient_code": "PT-30002"}`). Speak `reply`.
2. For each caller utterance, `POST /voice/calls/{call_id}/turns` with
   `{"text": "…", "language": "hi", "stt_confidence": 0.92}`. Speak `reply`; hang up if
   `end_call` is true; transfer to `transfer_to` if set.
3. When the line drops, `POST /voice/calls/{call_id}/end`.

Set `VOICE_API_TOKEN` and send it as the `X-Voice-Token` header.

## Prototype limits

- Calls in progress live in one server process (in-memory); run a single worker.
- No login for doctors yet; transcript views are audited anonymously.
- Latency: keep the server in the same region as the database. From a distant region each
  database round trip costs ~170 ms, and a turn needs several.
- Source leaflets are copyrighted (MedlinePlus/A.D.A.M., NHS trusts). Before real use,
  license them or replace them with the hospital's own material.
