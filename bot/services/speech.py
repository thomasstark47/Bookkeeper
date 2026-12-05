"""Service: speech — turns a voice message into text with faster-whisper, on this machine (no aiogram code here).

faster-whisper is imported inside the functions, so the bot starts without it
when VOICE_ENABLED is false. The model is created on the first transcription
and kept for later ones; faster-whisper downloads it into settings.models_dir
the first time. Audio stays in memory and is never written to disk.
"""
from __future__ import annotations

import asyncio
import functools
import io
from typing import TYPE_CHECKING

from core.config import settings

if TYPE_CHECKING:
    import numpy as np
    from faster_whisper import WhisperModel

BEAM_SIZE = 5
# Example entries written with digits nudge Whisper to write "50" rather than "fifty".
INITIAL_PROMPT = "noodle 50, coffee 45, grab 120 to office, rent 2500"


@functools.cache
def _model() -> WhisperModel:
    """Return the shared Whisper model, creating (and if needed downloading) it on first use."""
    from faster_whisper import WhisperModel

    return WhisperModel(
        settings.whisper_model,
        device="cpu",
        compute_type=settings.whisper_compute_type,
        download_root=settings.models_dir,
    )


def _decode(audio_bytes: bytes) -> np.ndarray:
    """Decode Telegram's ogg/opus (or any format FFmpeg reads) into 16 kHz mono samples."""
    from faster_whisper import decode_audio

    return decode_audio(io.BytesIO(audio_bytes))


def _language() -> str | None:
    """settings.whisper_language for Whisper: a language code, or None to detect it ("auto").

    English-only models (``*.en``) always transcribe English, whatever this says.
    """
    return None if settings.whisper_language == "auto" else settings.whisper_language


def transcribe(audio_bytes: bytes) -> str:
    """Return the text spoken in ``audio_bytes``, or "" when nothing is heard.

    This blocks for a second or more, so async callers should use
    ``transcribe_async``. Raises if the bytes are not audio.
    """
    audio = _decode(audio_bytes)
    segments, _info = _model().transcribe(
        audio,
        language=_language(),
        beam_size=BEAM_SIZE,
        vad_filter=True,
        initial_prompt=INITIAL_PROMPT,
    )
    return " ".join(text for segment in segments if (text := segment.text.strip()))


async def transcribe_async(audio_bytes: bytes) -> str:
    """``transcribe`` in a worker thread, so the bot keeps answering other messages."""
    return await asyncio.to_thread(transcribe, audio_bytes)
