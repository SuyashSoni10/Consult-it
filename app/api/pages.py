"""Server-rendered pages for doctors, and a browser simulator for trying the voice agent."""

import json
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.db.config import get_settings
from app.db.models.activity import EscalationStatus

from . import views
from .clinic import audit, update_escalation
from .deps import SessionDep

router = APIRouter(tags=["pages"], include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "web" / "templates")


def _local(value: datetime | None, fmt: str = "%d %b %H:%M") -> str:
    if value is None:
        return ""
    return value.astimezone(ZoneInfo(get_settings().hospital_timezone)).strftime(fmt)


templates.env.filters["local"] = _local
templates.env.globals["hospital"] = lambda: get_settings().hospital_name


def _key_status() -> list[str]:
    s = get_settings()
    missing = []
    if not s.llm_key_set:
        key = "GROQ_API_KEY" if s.llm_provider == "groq" else "ANTHROPIC_API_KEY"
        missing.append(f"{key} not set: the agent can't answer (callers hear a 'not set up yet' message).")
    if s.gnani_api_key is None:
        missing.append("GNANI_API_KEY not set: Gnani speech is off; use text or browser speech in the simulator.")
    return missing


templates.env.globals["key_status"] = _key_status


@router.get("/", response_class=HTMLResponse)
async def home(request: Request, session: SessionDep):
    return templates.TemplateResponse(
        request,
        "home.html",
        {
            "escalations": await views.list_escalations(session, EscalationStatus.OPEN),
            "patients": await views.list_patients(session),
            "calls": await views.recent_calls(session, 15),
        },
    )


@router.get("/patients/{code}", response_class=HTMLResponse)
async def patient_page(request: Request, code: str, session: SessionDep):
    detail = await views.patient_detail(session, code)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no patient {code}")
    return templates.TemplateResponse(request, "patient.html", {"p": detail})


@router.get("/calls/{call_id}", response_class=HTMLResponse)
async def call_page(request: Request, call_id: uuid.UUID, session: SessionDep):
    detail = await views.call_detail(session, call_id)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no call {call_id}")
    await audit(session, "view_transcript", "call", str(call_id))
    context = await views.rebuilt_context(session, call_id)
    pretty = json.dumps({k: v for k, v in (context or {}).items() if k != "system_prompt"}, indent=2, ensure_ascii=False)
    return templates.TemplateResponse(request, "call.html", {"c": detail, "context": context, "context_json": pretty})


@router.post("/escalations/{escalation_id}")
async def escalation_action(
    escalation_id: uuid.UUID, session: SessionDep, action: str = Form(pattern="^(acknowledge|resolve)$"), back: str = Form("/")
):
    await update_escalation(escalation_id, action, session)
    return RedirectResponse(back if back.startswith("/") else "/", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/add-patient", response_class=HTMLResponse)
async def add_patient_page(request: Request, session: SessionDep):
    from app.care_plans.patient_plan import Route
    from app.db.repositories import load_vocabulary

    from .enrolment import care_plan_options

    vocab = await load_vocabulary(session)
    return templates.TemplateResponse(
        request,
        "add_patient.html",
        {
            "plans": await care_plan_options(session),
            "drug_classes": [{"id": d.id, "name": d.name} for d in vocab.drug_classes],
            "comorbidities": [{"id": c.id, "name": c.name} for c in vocab.comorbidities],
            "routes": [r.value for r in Route],
            "timezone": get_settings().hospital_timezone,
        },
    )


@router.get("/simulator", response_class=HTMLResponse)
async def simulator(request: Request, session: SessionDep):
    token = get_settings().voice_api_token
    return templates.TemplateResponse(
        request,
        "simulator.html",
        {
            "patients": await views.list_patients(session),
            "voice_token": token.get_secret_value() if token else "",
            "speech_ready": get_settings().gnani_api_key is not None,
        },
    )
