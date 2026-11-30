"""Settings, and the button allow-list checked against the library itself."""

from __future__ import annotations

from pathlib import Path

import pytest
import sofabaton

from sofabaton_mcp.config import ALLOWED_BUTTONS, BUTTON_CODES, load_settings, state_dir


def test_button_codes_match_the_library():
    # BUTTON_CODES is a copy (so runtime needs only HTTP); this keeps it honest.
    for name, code in BUTTON_CODES.items():
        assert getattr(sofabaton.ButtonName, name) == code, name


def test_allow_list_and_codes_agree():
    assert set(BUTTON_CODES) == ALLOWED_BUTTONS


def test_power_buttons_are_not_pressable():
    # Starting/stopping activities goes through the confirming tools instead.
    assert {"POWER_ON", "POWER_OFF"}.isdisjoint(ALLOWED_BUTTONS)
    library = {k for k in dir(sofabaton.ButtonName) if k.isupper()}
    assert library - ALLOWED_BUTTONS == {"POWER_ON", "POWER_OFF"}


def test_settings(monkeypatch):
    monkeypatch.delenv("SOFABATON_URL", raising=False)
    monkeypatch.delenv("SOFABATON_HUB", raising=False)
    s = load_settings()
    assert (s.url, s.hub) == ("http://localhost:8480", None)
    monkeypatch.setenv("SOFABATON_URL", "http://pve-sbx:8480/")
    monkeypatch.setenv("SOFABATON_HUB", "Living Room")
    s = load_settings()
    assert (s.url, s.hub) == ("http://pve-sbx:8480", "Living Room")


# --- SOFABATON_FEEDBACK: off by default; on puts feedback.jsonl in the state directory ---
def test_feedback_is_off_by_default(monkeypatch, tmp_path):
    monkeypatch.setenv("SOFABATON_STATE_DIR", str(tmp_path))
    s = load_settings()
    assert s.feedback_file is None and not any("FEEDBACK" in p for p in s.problems)


@pytest.mark.parametrize("word", ["on", "ON", "1", "true", "yes"])
def test_feedback_on_uses_the_state_directory(monkeypatch, tmp_path, word):
    monkeypatch.setenv("SOFABATON_FEEDBACK", word)
    monkeypatch.setenv("SOFABATON_STATE_DIR", str(tmp_path))
    s = load_settings()
    assert s.feedback_file == str(tmp_path / "feedback.jsonl") and not any("FEEDBACK" in p for p in s.problems)


@pytest.mark.parametrize("word", ["off", "0", "false", "no", " "])
def test_feedback_off_words(monkeypatch, tmp_path, word):
    monkeypatch.setenv("SOFABATON_FEEDBACK", word)
    monkeypatch.setenv("SOFABATON_STATE_DIR", str(tmp_path))
    s = load_settings()
    assert s.feedback_file is None and not any("FEEDBACK" in p for p in s.problems)


def test_feedback_bad_value_is_a_problem_and_off(monkeypatch, tmp_path):
    monkeypatch.setenv("SOFABATON_FEEDBACK", "maybe")
    monkeypatch.setenv("SOFABATON_STATE_DIR", str(tmp_path))
    s = load_settings()
    assert s.feedback_file is None
    assert any("SOFABATON_FEEDBACK" in p and "expected on or off" in p for p in s.problems)


def test_feedback_state_directory_may_not_exist_yet(monkeypatch, tmp_path):
    # The store creates it (owner-only) on the first report, as harmony's history does with its config dir.
    monkeypatch.setenv("SOFABATON_FEEDBACK", "on")
    monkeypatch.setenv("SOFABATON_STATE_DIR", str(tmp_path / "state"))
    s = load_settings()
    assert s.feedback_file == str(tmp_path / "state" / "feedback.jsonl") and not s.problems
    assert not (tmp_path / "state").exists()  # loading creates nothing


def test_feedback_state_directory_that_cannot_be_written_is_a_problem(monkeypatch, tmp_path):
    monkeypatch.setenv("SOFABATON_FEEDBACK", "on")
    monkeypatch.setenv("SOFABATON_STATE_DIR", str(tmp_path))
    monkeypatch.setattr("os.access", lambda *a, **k: False)  # whatever the user, root included
    s = load_settings()
    assert s.feedback_file is None and any("can't be written" in p and "feedback is off" in p for p in s.problems)


def test_feedback_file_that_is_a_directory_is_a_problem(monkeypatch, tmp_path):
    (tmp_path / "feedback.jsonl").mkdir()
    monkeypatch.setenv("SOFABATON_FEEDBACK", "on")
    monkeypatch.setenv("SOFABATON_STATE_DIR", str(tmp_path))
    s = load_settings()
    assert s.feedback_file is None and any("is a directory" in p for p in s.problems)


def test_the_old_feedback_file_setting_is_named_as_replaced(monkeypatch, tmp_path):
    monkeypatch.setenv("SOFABATON_FEEDBACK_FILE", str(tmp_path / "feedback.jsonl"))
    monkeypatch.setenv("SOFABATON_STATE_DIR", str(tmp_path))
    s = load_settings()
    assert s.feedback_file is None  # it no longer turns anything on
    assert any("SOFABATON_FEEDBACK_FILE" in p and "SOFABATON_FEEDBACK=on" in p for p in s.problems)


def test_state_dir_default_follows_xdg(monkeypatch, tmp_path):
    monkeypatch.delenv("SOFABATON_STATE_DIR", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert state_dir() == tmp_path / "mcp-server-sofabaton"
    monkeypatch.delenv("XDG_STATE_HOME")
    assert state_dir() == Path.home() / ".local" / "state" / "mcp-server-sofabaton"
