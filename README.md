# Consult-it — Voice-First Recovery Care Companion

A full-stack, voice-first post-discharge healthcare prototype for patients recovering at home. Patients (or their caregivers) can call in or use the web companion to report symptoms, log medication doses, and ask questions about their recovery in English or Hindi. An AI voice agent answers strictly from the patient's enrolled care plan, evaluates every reported symptom through a **deterministic clinical rule engine**, and triggers real-time escalations for the care team in the doctors' dashboard.

> **Prototype Disclaimer:** The 20 bundled care plans in `data/` were extracted from public patient leaflets (MedlinePlus/A.D.A.M., NHS trusts) and have **not** been clinically reviewed. Do not use this prototype for real clinical care without medical review and proper licensing.

---

## Project Architecture

```mermaid
flowchart TB
    subgraph Clients["Users & Browser UI"]
        Doctor["Clinician / Doctor"]
        Patient["Patient / Caregiver"]
        Audio["Mic Capture (WAV) & Browser Speech"]
    end

    subgraph NextJS["Frontend - Next.js 16 (:3000)"]
        UI["VoiceCareApp UI\nDoctor Dashboard | Patient App | Call Simulator"]
        SpeechClient["Audio Helpers\nwavEncoder | speechSynthesis | SpeechRecognition"]
        Proxy["Next.js API Proxy\n/api/backend/[...path]\n(Injects X-Voice-Token)"]
    end

    subgraph FastAPI["Backend - FastAPI (:8000)"]
        ClinicAPI["Clinic JSON Router (/api/*)\nCapabilities, Enrolment, Patients, Calls, Escalations"]
        VoiceAPI["Voice Router (/voice/*)\nStart Call, Turns, Audio, Speak, End Call"]
        Pages["Jinja2 Pages (Legacy / Direct)\n/ , /simulator , /patients/{code} , /docs"]
    end

    subgraph Core["Agent, Speech & Clinical Safety Core"]
        CallSvc["CallService\n(In-memory active calls & patient identification)"]
        Agent["LangChain Agent + Safety Middleware\n- require_symptom_recording\n- speak_verbatim_instruction\n- speakable() sanitizer"]
        Tools["Agent Tools\nrecord_observations | record_medication_dose\nlog_unanswered_question | raise_concern | end_call"]
        Rules["Deterministic Rule Engine (app/agent/rules.py)\nEvaluates symptom thresholds & red flags"]
    end

    subgraph External["External AI & Speech Services"]
        LLM["LLM Provider\nGroq (openai/gpt-oss-120b) or Anthropic Claude"]
        Gnani["Gnani Vachana Speech\nSTT (prisma) & TTS (timbre-v2.5: Nalini / Kaveri)"]
    end

    subgraph Database["Persistence - PostgreSQL 18"]
        PG[("PostgreSQL 18 (consult_it)\n- Care Plan Templates & Clinical Vocabulary\n- Patients, Episodes, Readings, Doses\n- Escalations & Audit Log\n- Append-only Call Turns (DB Trigger)")]
    end

    Doctor --> UI
    Patient --> UI
    Patient --> Audio
    Audio --> SpeechClient
    UI <--> SpeechClient
    UI --> Proxy

    Proxy -->|"/api/*"| ClinicAPI
    Proxy -->|"/voice/*"| VoiceAPI
    Doctor -.->|Optional direct SSR| Pages

    ClinicAPI --> PG
    VoiceAPI --> CallSvc
    VoiceAPI <-->|"WAV <-> Text (optional)"| Gnani

    CallSvc <--> Agent
    Agent <--> LLM
    Agent --> Tools
    Tools --> Rules
    Tools --> PG
    CallSvc --> PG
```

### Voice Turn & Clinical Safety Flow

```mermaid
sequenceDiagram
    autonumber
    participant Caller as Patient / Simulator
    participant FE as Next.js Frontend & Proxy
    participant API as FastAPI (/voice)
    participant Gnani as Gnani STT / TTS
    participant Svc as CallService
    participant Agent as LangChain Agent & Middleware
    participant Rules as Rule Engine (rules.py)
    participant DB as PostgreSQL 18

    Caller->>FE: Speak or type message
    alt SpeechMode = gnani
        FE->>API: POST /voice/calls/{id}/audio (WAV body)
        API->>Gnani: STT transcribe(audio, lang)
        Gnani-->>API: transcript text
    else SpeechMode = browser / text
        FE->>API: POST /voice/calls/{id}/turns {text, language, stt_confidence}
    end

    API->>Svc: handle_turn(call_id, text)
    Svc->>DB: Append caller CallTurn (append-only)
    Svc->>Agent: Invoke with CallContext + Care Plan prompt

    alt Caller mentioned symptom without tool call
        Agent-->>Agent: require_symptom_recording drops reply & nudges LLM once
    end

    Agent->>Rules: record_observations(...)
    Rules-->>Agent: Matched rules & urgency tier

    alt Emergency / speak-verbatim rule matched
        Rules->>DB: Create open Escalation
        Agent-->>Agent: speak_verbatim_instruction overrides LLM with scripted emergency text
    end

    Agent-->>Svc: Sanitized reply + end_call / transfer_to flags
    Svc->>DB: Append agent CallTurn
    Svc-->>API: TurnResult

    opt SpeechMode = gnani
        API->>Gnani: TTS synthesize(reply, lang)
        Gnani-->>API: base64 WAV audio
    end

    API-->>FE: AgentReply / AudioReply
    FE-->>Caller: Display transcript & play audio
```

---

## Key Features & Safety Design

- **Urgency is decided in code, not by the LLM:** The model records reported observations via `record_observations`, and `app/agent/rules.py` deterministically evaluates warning-sign criteria trees and clinical thresholds.
- **Verbatim emergency instructions:** When an emergency or `speak_verbatim` rule triggers, `speak_verbatim_instruction` middleware intercepts the turn and returns the clinician-approved script (plus the emergency contact number) word-for-word before the LLM can paraphrase it.
- **Symptom recording guard:** `require_symptom_recording` middleware inspects replies when a caller mentions symptoms; if the model answered without calling `record_observations`, its response is discarded and it is re-prompted once to record the observation first.
- **Speech-safe output:** Agent replies are cleaned via `speakable()` (removing reasoning traces, markdown, lists, and non-spoken symbols).
- **Append-only clinical audit trail:** Call transcripts (`call_turns`) are protected by PostgreSQL append-only triggers created via Alembic migrations, and clinician dashboard actions are written to the audit log.
- **Graceful fallbacks:** If `GROQ_API_KEY` / `ANTHROPIC_API_KEY` is missing, the agent informs the caller that the assistant is not configured and gives the hospital/emergency number (`108` by default). If `GNANI_API_KEY` is missing, the frontend seamlessly falls back to browser Web Speech API (`SpeechRecognition` / `speechSynthesis`) or text input.

---

## Repository Structure

| Path | Description |
|---|---|
| `Frontend/` | Next.js 16 + React 19 + Tailwind CSS v4 frontend application |
| `Frontend/app/api/backend/[...path]/route.ts` | Server-side Next.js proxy forwarding `/api/*` and `/voice/*` to FastAPI and injecting `X-Voice-Token` |
| `Frontend/components/voice-care-app.tsx` | Main application shell switching between Doctor Dashboard, Patient App, and Voice Call Simulator |
| `Frontend/components/doctor/` | `PatientsListView`, `CaseDetailView`, `LiveAlertsView`, and `NewConsultationView` |
| `Frontend/components/patient/` | `PatientAppView` (patient login by `PT-...` code & check-in chat) and `VoiceCallView` (call simulator) |
| `Frontend/lib/api/consult-it.ts` | Typed API client wrapping all backend endpoints |
| `Frontend/lib/audio/` | Client audio utilities: `wavEncoder.ts` (WAV `Blob` recorder), `transcribe.ts` (Web Speech STT), `speechSynthesis.ts` (`gnani`, `browser`, `off` playback) |
| `Frontend/hooks/useVoiceCapture.ts` | Unified microphone capture hook supporting `gnani`, `browser`, and `off` speech modes |
| `app/main.py` | FastAPI entry point, lifespan initialization (`CallService`), and CORS configuration |
| `app/api/` | `clinic.py` (`/api/*` JSON), `voice.py` (`/voice/*` speech/call lifecycle), `enrolment.py`, `views.py`, `pages.py` |
| `app/agent/` | LangChain agent (`agent.py`), `CallService` (`service.py`), deterministic triage (`rules.py`), tools (`tools.py`), safety middleware (`safety.py`), prompt builder (`prompt.py`) |
| `app/care_plans/` | Pydantic schemas for care plan templates, clinical vocabulary, source verification, and validation |
| `app/speech/gnani.py` | Gnani Vachana STT (`prisma`) and TTS (`timbre-v2.5`) wrapper |
| `app/db/` | SQLAlchemy async models (`models/`), repositories, config, Alembic seed (`seed.py`) and demo data (`demo.py`) |
| `data/` | 20 care plan JSON templates, clinical vocabulary, and source registry |
| `migrations/` | Alembic schema migrations including Postgres `uuidv7()` and append-only transcript triggers |
| `docker/`, `Dockerfile`, `Frontend/Dockerfile` | Container definitions for the backend and the web app; `entrypoint.sh` runs migrations, seeding and Uvicorn |
| `docker-compose.yml` | One-command stack: `frontend` (Next.js, port 3000) + `backend` (FastAPI) + `db` (PostgreSQL 18) |

---

## Tech Stack

- **Frontend:** Next.js `16.4.6`, React `19`, TypeScript `5.7`, Tailwind CSS `v4`, Lucide Icons, shadcn/Base UI
- **Backend:** Python `>=3.13`, FastAPI, Uvicorn, SQLAlchemy (Async + `psycopg`), Alembic, Pydantic Settings
- **AI & Voice:** LangChain / LangGraph (`InMemorySaver`), Groq (`openai/gpt-oss-120b` default) or Anthropic Claude, Gnani Vachana (`gnani-vachana` SDK), Browser Web Speech API fallback
- **Database:** PostgreSQL `18` (uses native `uuidv7()`)

---

## Quick Start (one command, Docker)

### Prerequisites

- **Docker Desktop** (or Docker Engine + Compose v2). Nothing else: no Node, Python or API keys needed.

### Run

From the repository root:

```bash
docker compose up --build
```

Then open **http://localhost:3000**. (First build takes a few minutes; later starts are fast.)

| Page | URL |
|---|---|
| Doctor dashboard: patient list | http://localhost:3000/doctor |
| Patient case (record, alerts, call transcripts) | http://localhost:3000/doctor/patients/PT-20481 |
| Enrol a new patient | http://localhost:3000/doctor/enrol |
| Live escalations | http://localhost:3000/doctor/alerts |
| Patient app (mobile-first) | http://localhost:3000/patient |
| Voice call helpline | http://localhost:3000/call (add `?patient=PT-30002` to preselect a patient) |

This starts three containers:

| Service | What it is | Port |
|---|---|---|
| `frontend` | Next.js web app | **3000** (published) |
| `backend` | FastAPI voice agent + API | 8000, internal only (the frontend proxies to it) |
| `db` | PostgreSQL 18 | 5432, internal only |

On startup the backend automatically runs migrations (`alembic upgrade head`), loads the 20 care plans
(`python -m app.db.seed`) and seeds 4 demo patients with dates anchored to today (`python -m app.db.demo`).
The frontend waits until the backend is healthy.

If port 3000 is taken: `APP_PORT=3001 docker compose up --build`.

### API keys

Working Groq (LLM) and Gnani (speech) keys are built into `docker-compose.yml` as defaults, so the app is
fully functional out of the box. To use your own keys instead, export them or put them in a `.env` file
next to `docker-compose.yml`; anything you set overrides the built-in value:

```env
LLM_PROVIDER=groq              # or anthropic
GROQ_API_KEY=your_groq_key
# ANTHROPIC_API_KEY=your_anthropic_key
GNANI_API_KEY=your_gnani_key
```

### Stop / reset

```bash
docker compose down            # stop
docker compose down -v         # stop and wipe the database (re-seeded on next start)
```

---

## Alternative: Running the Frontend Locally Without Docker

```bash
cd Frontend
pnpm install                   # or npm install
BACKEND_URL=http://127.0.0.1:8000 pnpm dev
```

> **Note for production builds on Windows:** Next.js 16 uses Turbopack by default. If `npm run build` encounters a Turbopack worker error on Windows, build with Webpack instead:
> ```bash
> npx next build --webpack
> npm run start
> ```

---

## Alternative: Running Backend Locally Without Docker

If you have Python 3.13+, [`uv`](https://docs.astral.sh/uv/), and a local **PostgreSQL 18+** instance:

```bash
cp .env.example .env            # set DATABASE_URL=postgresql://... and optional API keys
uv sync
uv run alembic upgrade head     # create tables & safety triggers
uv run python -m app.db.seed    # load 20 care plans, vocabulary, sources
uv run python -m app.db.demo    # load 4 demo patients
uv run fastapi dev              # starts backend at http://127.0.0.1:8000
```

---

## Demo Patients & Walkthrough

Four demo patients are seeded automatically (with dates shifted relative to today):

| Patient Code | Name | Condition | Language |
|---|---|---|---|
| `PT-20481` | Asha Verma | Caesarean section (Day 6) | Hindi (`hi`) |
| `PT-30001` | Rahul Singh | Dengue fever (Day 4) | Hindi (`hi`) |
| `PT-30002` | Meera Iyer | Knee replacement (Day 9) | English (`en`) |
| `PT-30003` | Vikram Rao | Heart attack / MI (Day 5 post-discharge) | English (`en`) |

### App Modes in the UI (`http://localhost:3000`)

1. **Doctor Dashboard (`doctor` mode):**
   - **Patients:** View enrolled patients, active conditions, and open escalation badges.
   - **Patient Detail:** Inspect recovery timeline phases, prescriptions, recorded clinical readings, medication doses, unanswered questions, and full call transcripts.
   - **Live Alerts:** Review open escalations and `Acknowledge` or `Resolve` them.
   - **Enrol Patient:** Dynamic enrolment form powered by `GET /api/enrolment/options` and `GET /api/care-plans/{id}/requirements`.
2. **Patient App (`patient` mode):**
   - Sign in with a patient code (e.g., `PT-20481`) to view medications, care instructions, and launch an interactive voice/text check-in.
3. **Voice Call Simulator (`call` mode):**
   - Simulate inbound (by phone/ID) or outbound calls in English or Hindi using **Gnani** (WAV audio STT/TTS), **Browser** (Web Speech API), or **Off** (text-only) speech modes, and inspect the live agent context snapshot.

---

## API Overview

Interactive Swagger docs are available at **http://localhost:8000/docs** when the backend runs locally (in Docker the backend is internal only).

### Clinic API (`/api`)
- `GET /api/capabilities` — Hospital metadata, timezone, LLM & Gnani readiness flags
- `GET /api/enrolment/options` — Templates, drug classes, comorbidities, routes, timezone
- `GET /api/care-plans` & `GET /api/care-plans/{template_id}/requirements` — Care plan options and enrolment requirements
- `GET /api/patients`, `POST /api/patients`, `GET /api/patients/{code}` — Patient directory, enrolment, and full detail view
- `GET /api/calls`, `GET /api/calls/{call_id}` — Call history and append-only transcript detail
- `GET /api/escalations`, `POST /api/escalations/{id}/{acknowledge|resolve}` — Clinical alerts management

### Voice Layer API (`/voice`)
Protected by `X-Voice-Token` when `VOICE_API_TOKEN` is configured (handled automatically by the Next.js proxy):
- `POST /voice/calls` — Start an inbound or outbound call session
- `POST /voice/calls/{call_id}/turns` — Submit transcribed caller text and receive agent reply + flags (`end_call`, `transfer_to`, `escalations`)
- `POST /voice/calls/{call_id}/audio` — Submit WAV audio -> Gnani STT -> Agent -> Gnani TTS (returns transcript + base64 WAV)
- `POST /voice/speak` — Synthesize text to WAV via Gnani TTS
- `GET /voice/calls/{call_id}/context` — Inspect active call system prompt and context snapshot
- `POST /voice/calls/{call_id}/end` — Close call and persist summary

---

## Useful Development Checks

```bash
# Backend tests & validation (with uv)
uv run pytest -q
uv run python -m app.care_plans --sources-root "$SOURCES_ROOT"

# Frontend type-check & production build
cd Frontend
npx next typegen
npx tsc --noEmit
npx next build --webpack
```

---

## Known Prototype Limitations

- **PostgreSQL 18+ required:** Schema migrations rely on native `uuidv7()`.
- **Single-worker in-memory call state:** `CallService` keeps active call sessions in memory; restarting the backend closes in-progress calls (`close_stale_calls`).
- **No clinician authentication yet:** Clinician actions are logged anonymously in the audit table (`ActorKind.CLINICIAN`).
- **Telephony bridge not included:** Gnani provides STT/TTS; real PSTN phone calls require a telephony provider (such as Exotel or Plivo) forwarding audio/turns to `/voice/*`.
- **LLM rate limits:** Each turn includes the patient's active care plan context (~3–6k tokens) and symptom-recording turns invoke the model twice; Groq's free tier TPM limits may throttle rapid live calls.
