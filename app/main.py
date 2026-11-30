"""Consult-it API: the voice agent's call endpoints, the doctors' API and pages.

Run locally with `uv run fastapi dev` (see `[tool.fastapi]` in pyproject.toml).
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agent.service import CallService
from app.api import clinic, pages, voice
from app.db.config import get_settings
from app.db.session import get_engine, get_session_factory


@asynccontextmanager
async def lifespan(app: FastAPI):
    # One process holds the calls in progress (and the agent's per-call memory).
    app.state.calls = CallService(get_session_factory())
    await app.state.calls.close_stale_calls()  # calls cut off by a restart can't resume
    yield
    await get_engine().dispose()


app = FastAPI(
    title="Consult-it",
    summary="Voice recovery helpline for discharged patients, driven by their care plans.",
    lifespan=lifespan,
    max_body_size=1_000_000,
)
_origins = [o.strip() for o in get_settings().cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(voice.router)
app.include_router(clinic.router)
app.include_router(pages.router)
