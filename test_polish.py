"""Corrections, his voice, backup, the problem report, light mode and the sound page."""
import json, time, zipfile
from pathlib import Path
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication, QMessageBox
from simba import config
from simba.core import backup, teach
from simba.core.commands import Step, parse
from simba.voice.microphone import AutoVolume
from conftest import wait
from test_app import last


@pytest.mark.parametrize("heard, right, fixed", [
    ("What is the test today?", "date", "What is the date today?"), ("open crone", "Chrome", "open Chrome"),
    ("close the note bad", "notepad", "close the notepad"), ("open you tube please", "YouTube", "open YouTube please"),
    ("open the window", "bananas", None)])
def test_puts_the_right_word_in(heard, right, fixed):
    assert teach.meant(heard, right) == fixed


def test_ordinary_words_are_learned_only_in_their_sentence():
    assert teach.lessons("What is the test today?", "What is the date today?") == [("what is the test today", "what is the date today")]
    assert teach.lessons("open the true nas page", "open the TrueNAS page") == [("true nas", "TrueNAS")]


@pytest.mark.parametrize("said, name, mode", [("Simba, you go hide", "mascot", "hide"), ("come back now", "mascot", "show"),
    ("speak a bit slower", "pace", "slower"), ("normal speed", "pace", "normal"), ("say that again please", "again", ""),
    ("speak louder", "loudness", "louder"), ("I want you to stop listening", "conversation", "stop")])
def test_looser_wording(said, name, mode):
    assert parse(said) == Step(name, {"mode": mode})


def test_i_meant(simba):
    simba.handle("make folder Pomps"); wait(300)
    simba.handle("no, I meant Pumps"); wait(300)
    assert (Path.home() / "Documents/Pumps").is_dir()
    assert parse("I meant close Chrome").args["text"] == "close Chrome"
    simba.last_request = "open the window"; simba.handle("I meant bananas"); assert "Say the whole thing again" in last(simba)


def test_say_again_and_speed(simba):
    simba.settings["voice"] = True
    simba.handle("what time is it"); wait(300)
    said = simba.spoken[-1]
    simba.handle("say that again"); assert simba.spoken[-1] == said
    simba.handle("speak slower"); assert simba.speaker.speed == .85 and config.load()["voice_speed"] == .85
    for _ in range(9): simba.handle("speak slower")
    assert simba.speaker.speed == .6
    simba.handle("normal speed"); assert simba.speaker.speed == 1
    simba.handle("speak quieter"); assert simba.speaker.volume == .8


def test_double_press_keeps_listening(simba):
    calls = []
    simba.mic.toggle = lambda purpose="command", resume=False: calls.append(purpose)
    def press():
        simba.keyboard.event(0xA3, True); simba.keyboard.event(0x20, True); simba._watch_keys()
        simba.keyboard.event(0x20, False); simba.keyboard.event(0xA3, False); simba._watch_keys()
    simba.start_conversation, simba.started = lambda: simba.started.append(1), []
    press(); assert calls == ["command"] and not simba.started
    press(); assert simba.started == [1] and calls == ["command"]
    simba.listen_tap = -9; press(); time.sleep(.55); press(); assert simba.started == [1]


def test_backup_has_no_keys_and_restores(simba, monkeypatch):
    s = simba.settings
    s.update(tg_token="123456:TELEGRAM", call_me="Boss", brains=[{"name": "Groq", "url": "u", "model": "m", "key": "gsk_SECRET"}],
             voice_options={"elevenlabs": {"key": "el_SECRET", "model": ""}}, voice_services=[{"name": "X", "url": "http://x", "key": "x_SECRET"}])
    teach.save(["I like short answers"])
    path = backup.save(s)
    with zipfile.ZipFile(path) as z:
        everything = b"".join(z.read(n) for n in z.namelist()).decode("utf-8", "replace")
    assert "SECRET" not in everything and "TELEGRAM" not in everything and "short answers" in everything
    s.update(call_me="Someone", glow=0); teach.save([])
    backup.restore(path, s)
    assert s["call_me"] == "Boss" and s["glow"] == 100 and teach.facts() == ["I like short answers"]
    assert s["brains"][0]["key"] == "gsk_SECRET" and s["voice_options"]["elevenlabs"]["key"] == "el_SECRET" and s["tg_token"]
    bad = path.with_name("bad.zip"); bad.write_bytes(b"nope")
    with pytest.raises(RuntimeError, match="Nothing was changed"):
        backup.restore(bad, s)
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../evil.py", "x"); z.writestr("simba-backup.json", json.dumps({"settings": {"unknown": 1, "glow": "text", "call_me": "Ok"}}))
    backup.restore(bad, s)
    assert s["call_me"] == "Ok" and s["glow"] == 100 and "unknown" not in s and not (path.parent.parent / "evil.py").exists()


def test_weekly_backup_keeps_three(simba):
    for _ in range(5):
        simba.settings["last_backup"] = ""; assert backup.weekly(simba.settings); time.sleep(1.01)
    assert backup.weekly(simba.settings) is None
    assert len(list(backup.folder().glob("Simba auto backup *.zip"))) == 3


def test_report_has_no_keys(simba):
    simba.settings["brains"] = [{"name": "Groq", "url": "u", "model": "m", "key": "gsk_SECRET99"}]; simba.settings["words"] = "private = thing"
    simba.note(new=True, heard="open crome", did="error 401: gsk_SECRET99 refused")
    text = simba.save_report().read_text(encoding="utf-8")
    assert "open crome" in text and "gsk_SECRET99" not in text and "(key removed)" in text and "private = thing" not in text
    assert "Microphone: Windows default" in text


def test_light_mode(simba):
    simba.settings["light"] = True; simba.apply_listening(); assert simba.mic.live is False
    simba.mascot.lively_until = simba.mascot.flash_until = 0; simba._tick(); assert simba.timers["_tick"].interval() == 120
    simba.busy = True; simba._tick(); assert simba.timers["_tick"].interval() == 40
    simba.busy = False; simba.mic.models["tiny.en"] = object(); simba.last_active = time.monotonic() - 301
    simba._every_second(); assert not simba.mic.models


def test_long_answers_use_three_lines(simba):
    simba.mascot.caption = "Today is Friday, December 25, 2026."; simba.mascot.grab(); one = simba.mascot.bubble_top
    simba.mascot.caption = "word " * 200; simba.mascot.grab()
    assert 0 <= simba.mascot.bubble_top < one


def test_automatic_volume():
    auto, quiet = AutoVolume(), np.full(1280, .03, np.float32)
    for _ in range(600): gain = auto(quiet)
    assert 7 < gain <= 8
    assert auto(np.full(1280, .9, np.float32)) == 1.0 and auto(np.zeros(1280, np.float32)) < 1.1      # silence is not pumped up


def test_record_and_listen(simba):
    played = []
    simba.speaker.play = lambda rate, audio: played.append((rate, len(audio)))
    simba.mic._open = lambda: True
    simba.open_settings("Sound"); test = simba.settings_window.recorder
    test.start()
    for _ in range(60):
        if simba.mic.tap: simba.mic.tap(np.full(1280, .2, np.float32))
    assert played and played[0][0] == 16000 and played[0][1] >= 64000 and simba.mic.tap is None and "good" in test.words.text()


def test_choosing_voices(simba):
    simba.open_settings("Voice"); w = simba.settings_window; p = w.picker
    pick = lambda name: p.engine.setCurrentIndex(p.engine.findData(name))
    assert p.current == "piper" and p.voice.count() == 4
    pick("other"); w.save(); assert "name and an address" in w.saved.text()
    p.boxes["name"].setText("Home"); p.boxes["url"].setText("http://pc:8880/v1"); p.boxes["key"].setText("k"); p.boxes["voice"].setText("anna")
    w.save(); assert w.saved.text() == "Saved."
    assert simba.settings["voice_engine"] == "other:Home" and simba.speaker.options["voice"] == "anna"
    pick("elevenlabs"); p.boxes["key"].setText("el"); p._show_voices("elevenlabs", [("a", "George"), ("b", "Me (yours)")]); p.voice.setCurrentIndex(1)
    w.save(); assert simba.speaker.engine == "elevenlabs" and simba.speaker.name == "b" and simba.speaker.options["key"] == "el"
    pick("other:Home"); assert p.boxes["voice"].text() == "anna"
    p._remove(); w.save(); assert simba.settings["voice_engine"] == "piper" and simba.settings["voice_services"] == []


def test_restore_restarts(simba, monkeypatch):
    path, codes = backup.save(simba.settings), []
    simba.open_settings("Backup and help"); w = simba.settings_window
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes); monkeypatch.setattr(QApplication, "exit", codes.append)
    time.sleep(1.01); w.restore_from(str(path)); assert codes == [77]


def test_stage_one_settings_move_over(app):
    config.FILE.write_text(json.dumps({"version": 2, "listen_key": "f9", "hold_key": "rctrl+b", "hold_to_talk": False, "free_key": "", "pos": [500, 400]}))
    s = config.load()
    assert s["listen_key"] == ["f9"] and s["hold_key"] == [] and s["free_key"] == [] and s["stop_key"] == ["rctrl+backspace"] and s["pos"] == [472, 356]
