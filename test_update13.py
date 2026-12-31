"""Version 1.3: cloud fallback, locked keys, stricter waking, and the routines editor."""
import json
import time
import numpy as np
import pytest
from PySide6.QtWidgets import QMessageBox
from simba import config
from simba.core import commands, errors, routines
from simba.ui.routine_editor import CommandEditor, RoutineEditor
from simba.voice import wake
from simba.voice.cloud import Cloud
from simba.windows import secrets
from conftest import wait


def test_cloud_answers():
    assert Cloud(lambda a: "open chrome")(None) == ("open chrome", None)


def test_slow_cloud_is_dropped_and_rested():
    now, calls = [100.0], []
    cloud = Cloud(lambda a: calls.append(1) or time.sleep(1), wait=.1, rest=60, clock=lambda: now[0])
    began = time.monotonic()
    text, why = cloud(None)
    assert text is None and "no answer" in why and time.monotonic() - began < .6
    assert cloud(None) == (None, "") and len(calls) == 1                 # resting: not even tried
    now[0] += 61
    assert cloud(None) == (None, "") and len(calls) == 2                 # tried again, but not announced twice


def test_cloud_recovers_and_reports_again():
    now, answers = [0.0], iter([RuntimeError("error 429"), "hello", RuntimeError("error 429")])

    def send(_audio):
        value = next(answers)
        if isinstance(value, Exception):
            raise value
        return value
    cloud = Cloud(send, rest=10, clock=lambda: now[0])
    assert cloud(None)[1] == "error 429"
    now[0] = 11
    assert cloud(None) == ("hello", None) and cloud(None)[1] == "error 429"
    assert "limit" in errors.friendly("Cloud listening: error 429 groq")[0]
    assert errors.friendly("Cloud listening: unreachable")[1] is None
    assert errors.friendly("Cloud listening: error 401 groq")[1] == "brains"


@pytest.fixture
def fake_lock(monkeypatch):
    monkeypatch.setattr(secrets, "lock_bytes", lambda d: bytes(b ^ 90 for b in d))
    monkeypatch.setattr(secrets, "unlock_bytes", lambda d: bytes(b ^ 90 for b in d))


def test_keys_are_locked_on_disk_and_plain_in_use(fake_lock):
    config.FILE.write_text(json.dumps({"version": 3, "tg_token": "123:TOKEN", "brains": [{"name": "G", "key": "gsk_SECRET"}],
                                       "voice_options": {"elevenlabs": {"key": "el_SECRET"}},
                                       "voice_services": [{"name": "x", "key": ""}]}))
    s = config.load()
    s.save()
    on_disk = config.FILE.read_text()
    assert "SECRET" not in on_disk and "TOKEN" not in on_disk and "dpapi:" in on_disk
    again = config.load()
    assert again["brains"][0]["key"] == "gsk_SECRET" and again["tg_token"] == "123:TOKEN"
    assert again["voice_options"]["elevenlabs"]["key"] == "el_SECRET" and s["brains"][0]["key"] == "gsk_SECRET"


def test_a_key_from_another_pc_reads_as_empty(fake_lock, monkeypatch):
    locked = secrets.lock("abc")

    def refuse(_data):
        raise OSError
    monkeypatch.setattr(secrets, "unlock_bytes", refuse)
    assert secrets.unlock(locked) == "" and secrets.unlock("plain") == "plain"


class Score:
    def score(self, _windows):
        return np.array([9.0])


def test_what_woke_him_is_recorded():
    engine = wake.HeySimba(["hey simba"], .5)
    engine.model.score = Score().score                      # pretend the model is sure
    assert any(engine.feed(np.zeros(1280, np.float32)) for _ in range(30)) and "score 9.0" in engine.why


def test_extra_phrases_are_stricter(monkeypatch):
    seen = []
    monkeypatch.setattr(wake, "Sherpa", lambda phrases, sensitivity: seen.append(sensitivity))
    wake.HeySimba(["hey simba", "hey man"], .9)
    assert seen == [.35]


def test_phrase_and_step_checks():
    data = {"start work": []}
    assert routines.phrase_problem("", data) and routines.phrase_problem("Hey Simba go", data)
    assert routines.phrase_problem("stop", data) and routines.phrase_problem("Start Work", data)
    assert not routines.phrase_problem("start work", data, "start work") and not routines.phrase_problem("study time", data)
    assert not routines.step_problem("open notepad") and routines.step_problem("make me a sandwich")


def test_damaged_file_is_never_overwritten(tmp_path):
    path = tmp_path / "r.json"
    path.write_text("{broken")
    with pytest.raises(routines.Damaged):
        routines.load(path)
    routines.start_fresh(path)
    assert routines.load(path) == {} and (tmp_path / "r.old").read_text() == "{broken"


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(commands, "ROUTINES", tmp_path / "routines.json")
    monkeypatch.setattr(commands, "CUSTOM", tmp_path / "commands.json")
    return tmp_path


def test_editor_adds_edits_and_deletes(simba, files, monkeypatch):
    simba.open_settings("Routines")
    w = simba.settings_window
    listing, own = w.lists
    box = RoutineEditor(listing, {}, None)
    box.phrase.setText("Study Time"); box.steps[0].setText("make me a sandwich"); box.try_save()
    assert box.result is None and "don't understand" in box.message.text()
    box.steps[0].setText("open notepad"); box.add_step("brightness 60"); box.move_step(box.steps[1], -1); box.try_save()
    assert box.result == ("study time", ["brightness 60", "open notepad"])
    listing.put(None, *box.result)
    assert "study time" in listing.rows and commands.parse("study time").name == "steps"
    box = RoutineEditor(listing, routines.load(listing.path), "study time")
    box.remove_step(box.steps[0]); box.try_save()
    listing.put("study time", *box.result)
    assert routines.load(listing.path) == {"study time": ["open notepad"]}
    command = CommandEditor(own, {}, None)
    command.phrase.setText("open my site"); command.kind.setCurrentIndex(1); command.target.setText("example.com")
    command.try_save(); assert command.result is None
    command.target.setText("https://example.com"); command.try_save()
    own.put(None, *command.result)
    assert routines.load(own.path) == {"open my site": {"open": "https://example.com"}}
    again = CommandEditor(own, {"run it": {"run": ["a.exe", "-x"]}}, "run it")
    assert again.value() == {"run": ["a.exe", "-x"]}                      # extra arguments are kept
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    listing.delete("study time")
    assert routines.load(listing.path) == {} and not listing.rows


def test_editor_test_button_and_damaged_file(simba, files):
    (files / "routines.json").write_text("{oops")
    simba.open_settings("Routines")
    w = simba.settings_window
    listing = w.lists[0]
    assert not listing.add_button.isEnabled()
    listing.reset()
    assert listing.add_button.isEnabled() and (files / "routines.old").exists()
    heard = []
    w._try_entry(["what time is it"], heard.append); wait(400)
    assert heard and "It's" in heard[0] and not simba.busy


def test_unreadable_keys_are_kept_aside(fake_lock, monkeypatch):
    config.FILE.write_text(json.dumps({"version": 3, "brains": [{"name": "G", "key": secrets.lock("abc")}]}))
    monkeypatch.setattr(secrets, "unlock_bytes", lambda d: (_ for _ in ()).throw(OSError()))
    aside = config.FILE.with_suffix(".locked-keys.json")
    aside.unlink(missing_ok=True)
    assert config.load()["brains"][0]["key"] == "" and "dpapi:" in aside.read_text()
