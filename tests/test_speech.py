"""Tests for bot.services.speech with a fake Whisper model; no model is ever downloaded here.

The last test transcribes your own recordings in tests/fixtures/voice/ (git-ignored)
with the real model. It runs only when VOICE_ENABLED is true and the folder has
audio files: ``python -m pytest -s tests/test_speech.py``. A recording may have a
same-named .txt file with the expected entry, e.g. ``noodle 50``.
"""
import asyncio
import sys
import types
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from bot.services import speech
from bot.services.number_words import words_to_digits
from bot.services.parser import parse
from core.config import settings

VOICE_FIXTURES = Path(__file__).parent / "fixtures" / "voice"
AUDIO_SUFFIXES = {".ogg", ".oga", ".opus", ".mp3", ".m4a", ".wav"}


@dataclass
class FakeSegment:
    text: str


class FakeModel:
    """Stands in for WhisperModel: records transcribe() calls and returns ``texts`` as segments."""

    def __init__(self, texts: list[str]) -> None:
        self.texts = texts
        self.calls: list[tuple[Any, dict[str, Any]]] = []

    def transcribe(self, audio: Any, **kwargs: Any) -> tuple[Any, None]:
        self.calls.append((audio, kwargs))
        return (FakeSegment(text) for text in self.texts), None


@pytest.fixture
def fake_model(monkeypatch: pytest.MonkeyPatch) -> FakeModel:
    """Replace the model and the audio decoder; decoding just tags the bytes."""
    model = FakeModel([" Noodle 50."])
    monkeypatch.setattr(speech, "_model", lambda: model)
    monkeypatch.setattr(speech, "_decode", lambda audio_bytes: ("decoded", audio_bytes))
    return model


def test_transcribe_returns_stripped_text(fake_model: FakeModel) -> None:
    assert speech.transcribe(b"ogg") == "Noodle 50."


def test_transcribe_joins_segments(fake_model: FakeModel) -> None:
    fake_model.texts = [" grab one hundred", "  ", " twenty to office "]
    assert speech.transcribe(b"ogg") == "grab one hundred twenty to office"


def test_transcribe_returns_empty_text_for_silence(fake_model: FakeModel) -> None:
    fake_model.texts = []
    assert speech.transcribe(b"ogg") == ""


def test_transcribe_passes_decoded_audio_and_options(
    fake_model: FakeModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "whisper_language", "en")
    speech.transcribe(b"ogg")
    [(audio, kwargs)] = fake_model.calls
    assert audio == ("decoded", b"ogg")
    assert kwargs == {
        "language": "en",
        "beam_size": 5,
        "vad_filter": True,
        "initial_prompt": "noodle 50, coffee 45, grab 120 to office, rent 2500",
    }


@pytest.mark.parametrize(
    ("setting", "language"), [("auto", None), ("en", "en"), ("th", "th"), ("my", "my")]
)
def test_transcribe_language_follows_setting(
    fake_model: FakeModel, monkeypatch: pytest.MonkeyPatch, setting: str, language: str | None
) -> None:
    """With "auto" Whisper detects the language; any other value is passed on as is."""
    monkeypatch.setattr(settings, "whisper_language", setting)
    speech.transcribe(b"ogg")
    assert fake_model.calls[0][1]["language"] == language


def test_transcribe_async_runs_in_a_thread(
    fake_model: FakeModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[Any] = []

    async def fake_to_thread(func: Any, /, *args: Any) -> Any:
        calls.append((func, args))
        return func(*args)

    monkeypatch.setattr(speech.asyncio, "to_thread", fake_to_thread)
    assert asyncio.run(speech.transcribe_async(b"ogg")) == "Noodle 50."
    assert calls == [(speech.transcribe, (b"ogg",))]


def test_model_is_created_lazily_from_settings_and_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    class FakeWhisperModel:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            created.append((args, kwargs))

    monkeypatch.setitem(
        sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisperModel)
    )
    monkeypatch.setattr(settings, "whisper_model", "base.en")
    monkeypatch.setattr(settings, "whisper_compute_type", "int8")
    monkeypatch.setattr(settings, "models_dir", "data/models")
    speech._model.cache_clear()
    try:
        first = speech._model()
        assert speech._model() is first
    finally:
        speech._model.cache_clear()
    assert created == [
        (("base.en",), {"device": "cpu", "compute_type": "int8", "download_root": "data/models"})
    ]


def _recordings() -> list[Path]:
    if not VOICE_FIXTURES.is_dir():
        return []
    return sorted(p for p in VOICE_FIXTURES.iterdir() if p.suffix.lower() in AUDIO_SUFFIXES)


@pytest.mark.skipif(not settings.voice_enabled, reason="VOICE_ENABLED is false")
@pytest.mark.skipif(not _recordings(), reason="no recordings in tests/fixtures/voice/")
@pytest.mark.parametrize("recording", _recordings(), ids=lambda p: p.name)
def test_local_recording(recording: Path) -> None:
    """Uses the real model (downloaded into MODELS_DIR on the first run)."""
    heard = speech.transcribe(recording.read_bytes())
    entry = parse(words_to_digits(heard))
    print(f"\n{recording.name}: heard {heard!r} -> {entry}")
    assert heard, "nothing was heard"
    expected_file = recording.with_suffix(".txt")
    if expected_file.exists():
        expected = parse(expected_file.read_text())
        assert expected is not None, f"{expected_file.name} has no amount"
        assert entry is not None, f"no amount in {heard!r}"
        assert entry.amount == expected.amount
        assert entry.item.casefold() == expected.item.casefold()
    else:
        assert entry is None or entry.amount > Decimal(0)
