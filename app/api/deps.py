from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.service import CallService
from app.db.config import get_settings
from app.db.session import get_session_factory


def get_calls(request: Request) -> CallService:
    return request.app.state.calls


async def get_session() -> AsyncIterator[AsyncSession]:
    async with get_session_factory()() as session:
        yield session


def check_voice_token(x_voice_token: Annotated[str | None, Header()] = None) -> None:
    """The speech provider must send the shared token, when one is configured."""
    expected = get_settings().voice_api_token
    if expected is not None and x_voice_token != expected.get_secret_value():
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid voice token")


CallsDep = Annotated[CallService, Depends(get_calls)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
