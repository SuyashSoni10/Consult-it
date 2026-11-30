"""Gnani Vachana speech-to-text and text-to-speech.

The agent only handles text; this module turns caller audio into text and replies into audio.
The Gnani SDK is synchronous (HTTP), so calls run in a worker thread to keep the server responsive.
"""

import asyncio
from functools import lru_cache

from app.db.config import get_settings

LANGUAGE_CODES = {"en": "en-IN", "hi": "hi-IN", "mr": "mr-IN", "ta": "ta-IN", "te": "te-IN", "bn": "bn-IN"}


class SpeechNotConfigured(RuntimeError):
    pass


def language_code(language: str | None) -> str:
    return LANGUAGE_CODES.get((language or "en").split("-")[0], "en-IN")


@lru_cache
def _clients():
    from gnani.stt.client import GnaniSTTClient
    from gnani.tts.client import GnaniTTSClient

    key = get_settings().gnani_api_key
    if key is None:
        raise SpeechNotConfigured("GNANI_API_KEY is not set (add it to .env)")
    return GnaniSTTClient(api_key=key.get_secret_value(), timeout=30), GnaniTTSClient(api_key=key.get_secret_value(), timeout=30)


async def transcribe(audio: bytes, language: str | None, filename: str = "speech.wav") -> str:
    """Caller audio (wav, mp3, ogg, ...) -> text, in the call's language."""
    stt, _ = _clients()
    result = await asyncio.to_thread(stt.transcribe_bytes, audio, filename=filename, language_code=language_code(language))
    return (result.get("transcript") or "").strip()


async def synthesize(text: str, language: str | None) -> bytes:
    """Reply text -> 16 kHz WAV audio, in the configured voice for the language."""
    from gnani.tts.client import AudioConfig

    _, tts = _clients()
    s = get_settings()
    lang = language_code(language)
    voice = s.gnani_voice_hi if lang == "hi-IN" else s.gnani_voice_en
    return await asyncio.to_thread(
        tts.synthesize,
        text,
        voice,
        model=s.gnani_tts_model,
        language=lang,
        audio_config=AudioConfig(sample_rate=16000, encoding="linear_pcm", container="wav"),
    )
