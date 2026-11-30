"""Endpoints for the speech layer (Gnani STT/TTS, or the browser simulator).

The speech layer turns the caller's audio into text, posts it here, and speaks back `reply`.
It should hang up when `end_call` is true, and transfer the call when `transfer_to` is set.

    POST /voice/calls                   a call starts (inbound or outbound)
    POST /voice/calls/{call_id}/turns   the caller said something
    POST /voice/calls/{call_id}/end     the call ended (hang-up, transfer, failure)
"""

import base64
import logging
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response, status
from pydantic import BaseModel, Field

from app.agent.service import CallNotActive, TurnResult
from app.db.models.activity import CallDirection, CallStatus
from app.speech import gnani as speech

from .deps import CallsDep, check_voice_token

log = logging.getLogger(__name__)

router = APIRouter(prefix="/voice", tags=["voice"], dependencies=[Depends(check_voice_token)])


class StartCall(BaseModel):
    direction: CallDirection = CallDirection.INBOUND
    caller_number: str | None = Field(default=None, max_length=24, description="Caller ID, used to recognise the patient")
    patient_code: str | None = Field(default=None, max_length=32, description="Known patient (required for outbound calls)")
    provider: str = Field(default="gnani", max_length=40)
    provider_call_id: str | None = Field(default=None, max_length=120)
    language: str | None = Field(default=None, max_length=16, description="Language code, e.g. 'hi' or 'en'")


class CallerTurn(BaseModel):
    text: str = Field(max_length=4000, description="What the caller said (speech-to-text output)")
    language: str | None = Field(default=None, max_length=16, description="Language the STT detected")
    stt_confidence: float | None = Field(default=None, ge=0, le=1)


class EndCall(BaseModel):
    status: CallStatus = CallStatus.COMPLETED


class AgentReply(BaseModel):
    call_id: uuid.UUID
    reply: str = Field(description="Text to speak to the caller")
    language: str
    identified: bool
    patient_code: str | None
    end_call: bool = Field(description="Hang up after speaking the reply")
    transfer_to: str | None = Field(description="Transfer the call to this number after speaking the reply")
    escalations: list[dict[str, Any]]


class EndedCall(BaseModel):
    call_id: uuid.UUID
    summary: str | None


def _reply(r: TurnResult) -> AgentReply:
    return AgentReply(
        call_id=r.call_id,
        reply=r.reply,
        language=r.language,
        identified=r.identified,
        patient_code=r.patient_code,
        end_call=r.end_call,
        transfer_to=r.transfer_to,
        escalations=r.escalations,
    )


CallId = Annotated[uuid.UUID, Path(description="The call id returned when the call started")]


@router.post("/calls", status_code=status.HTTP_201_CREATED)
async def start_call(body: StartCall, calls: CallsDep) -> AgentReply:
    try:
        result = await calls.start_call(
            direction=body.direction,
            caller_number=body.caller_number,
            patient_code=body.patient_code,
            provider=body.provider,
            provider_call_id=body.provider_call_id,
            language=body.language,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from None
    return _reply(result)


@router.post("/calls/{call_id}/turns")
async def caller_turn(call_id: CallId, body: CallerTurn, calls: CallsDep) -> AgentReply:
    try:
        result = await calls.handle_turn(call_id, body.text, language=body.language, stt_confidence=body.stt_confidence)
    except CallNotActive as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from None
    return _reply(result)


class AudioReply(AgentReply):
    transcript: str = Field(description="What speech-to-text heard")
    audio_b64: str | None = Field(description="The reply as WAV audio, base64 (null if speech synthesis failed)")


@router.post("/calls/{call_id}/audio")
async def caller_audio(call_id: CallId, request: Request, calls: CallsDep, language: str | None = None) -> AudioReply:
    """One caller utterance as audio (WAV body): Gnani speech-to-text, the agent, Gnani text-to-speech."""
    audio = await request.body()
    if not audio:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "empty audio")
    lang = language or calls.call_language(call_id)
    try:
        transcript = await speech.transcribe(audio, lang)
    except speech.SpeechNotConfigured as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None
    try:
        result = await calls.handle_turn(call_id, transcript, language=language)
    except CallNotActive as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from None
    reply = _reply(result)
    return AudioReply(**reply.model_dump(), transcript=transcript, audio_b64=await _speak_b64(result.reply, result.language))


class SpeakRequest(BaseModel):
    text: str = Field(max_length=2000)
    language: str | None = Field(default=None, max_length=16)


@router.post("/speak", response_class=Response, responses={200: {"content": {"audio/wav": {}}}})
async def speak(body: SpeakRequest) -> Response:
    """Text -> WAV with Gnani text-to-speech (used for the greeting in the simulator)."""
    try:
        audio = await speech.synthesize(body.text, body.language)
    except speech.SpeechNotConfigured as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None
    return Response(content=audio, media_type="audio/wav")


async def _speak_b64(text: str, language: str) -> str | None:
    try:
        return base64.b64encode(await speech.synthesize(text, language)).decode()
    except Exception:  # the text reply still goes back; the caller just doesn't hear it
        log.exception("text-to-speech failed")
        return None


@router.get("/calls/{call_id}/context")
async def call_context(call_id: CallId, calls: CallsDep) -> dict[str, Any]:
    """Debugging: the system prompt, patient profile and plans the agent is using on a live call."""
    snapshot = calls.context_snapshot(call_id)
    if snapshot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"call {call_id} is not in progress")
    return snapshot


@router.post("/calls/{call_id}/end")
async def end_call(call_id: CallId, body: EndCall, calls: CallsDep) -> EndedCall:
    try:
        summary = await calls.end_call(call_id, body.status)
    except CallNotActive as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from None
    return EndedCall(call_id=call_id, summary=summary)
