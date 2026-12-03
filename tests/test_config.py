from pathlib import Path

import pytest

from meeting_notes import config
from meeting_notes.config import Config


def test_recording_cap_defaults_to_one_hour_and_can_be_configured(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("MEETING_NOTES_MAX_RECORDING_SECONDS", raising=False)
    assert Config.from_env().max_recording_seconds == 3600
    monkeypatch.setenv("MEETING_NOTES_MAX_RECORDING_SECONDS", "5400")
    assert Config.from_env().max_recording_seconds == 5400


@pytest.mark.parametrize("seconds", [0, -1, float("nan"), float("inf")])
def test_recording_cap_cannot_be_disabled_with_invalid_values(seconds: float):
    with pytest.raises(ValueError, match="positive and finite"):
        Config(
            data_dir=Path("data"),
            notes_dir=Path("notes"),
            model="fake",
            max_recording_seconds=seconds,
        )


@pytest.mark.parametrize("override", [False, True])
def test_control_settings_use_the_same_data_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, override: bool
):
    default = tmp_path / "default"
    monkeypatch.setattr(config, "DEFAULT_DATA_DIR", default)
    monkeypatch.delenv("MEETING_NOTES_DATA_DIR", raising=False)
    if override:
        monkeypatch.setenv("MEETING_NOTES_DATA_DIR", str(tmp_path / "override"))
    expected = Config.from_env().data_dir
    monkeypatch.setenv("MEETING_NOTES_NUM_CTX", "not-an-integer")
    monkeypatch.setenv("MEETING_NOTES_MAX_RECORDING_SECONDS", "0")

    assert Config.from_env(control_only=True).data_dir == expected


def test_full_settings_keep_valid_environment_overrides(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MEETING_NOTES_NUM_CTX", "16384")
    monkeypatch.setenv("MEETING_NOTES_MAX_RECORDING_SECONDS", "120")
    monkeypatch.setenv("MEETING_NOTES_MODEL", "synthetic-transcriber")
    monkeypatch.setenv("MEETING_NOTES_SUMMARY_MODEL", "synthetic-summarizer")

    settings = Config.from_env()

    assert settings.num_ctx == 16384
    assert settings.max_recording_seconds == 120
    assert settings.model == "synthetic-transcriber"
    assert settings.summary_model == "synthetic-summarizer"
