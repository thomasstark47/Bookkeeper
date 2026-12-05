"""Tests for the voice input settings in core.config."""
import pytest
from pydantic import ValidationError

from core.config import Settings


def _settings(**overrides: object) -> Settings:
    """Build Settings without reading .env."""
    return Settings(_env_file=None, **overrides)


def test_voice_defaults() -> None:
    s = _settings()
    assert s.voice_enabled is False
    assert s.whisper_model == "small.en"
    assert s.whisper_language == "auto"
    assert s.whisper_compute_type == "int8"
    assert s.models_dir == "data/models"
    assert s.max_voice_seconds == 30


@pytest.mark.parametrize("language", ["auto", "en", "th", "my"])
def test_whisper_language_accepts_supported(language: str) -> None:
    assert _settings(whisper_language=language).whisper_language == language


def test_whisper_language_rejects_unsupported() -> None:
    with pytest.raises(ValidationError):
        _settings(whisper_language="fr")


def test_max_voice_seconds_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        _settings(max_voice_seconds=0)
