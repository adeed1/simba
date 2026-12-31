"""The whole of Simba, with a pretend microphone, keyboard and brain."""
from pathlib import Path
import numpy as np
import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox
from simba import config
from simba.core import agent, brains, commands, reminders
from simba.features import dictating as dictating_module
from simba.tools import system
from simba.ui.theme import style
from PySide6.QtCore import QTimer
from simba.windows import keys


def wait(ms):
    QTest.qWait(ms)


def last(a):
    return a.history[-1]["content"]


def test_a_command_runs_and_he_hops(simba):
    assert simba.handle("make folder Pumps") and simba.busy
    wait(300)
    assert (Path.home() / "Documents/Pumps").is_dir() and not simba.busy
    assert simba.mascot.flash == "done" and simba.entries[-1].took is not None and "Pumps" in simba.entries[-1].did
    simba.handle("undo"); wait(300)
    assert not (Path.home() / "Documents/Pumps").exists()


def test_voice_goes_through_the_quick_box(simba):
    simba._heard("Hey Simba, make folder Voice")
    assert simba.quick.isVisible()
    wait(2100)
    assert (Path.home() / "Documents/Voice").is_dir() and not simba.quick.isVisible()


def test_escape_cancels_before_sending(simba):
    simba._heard("make folder Never"); simba._escape(); wait(1900)
    assert not (Path.home() / "Documents/Never").exists()


def test_only_his_name_listens_again_once(simba):
    calls = []
    simba.mic.toggle = lambda purpose="command", resume=False: calls.append(purpose)
    simba._called(); simba._heard("Hey Simba."); wait(50); simba._heard("Hey Simba."); wait(50)
    assert calls == ["command", "command"]


def test_yes_and_no_by_voice(simba, monkeypatch):
    ran = []
    monkeypatch.setattr(system, "powershell", lambda script: ran.append(script) or "")
    for answer, expected in (("yes", 1), ("no", 1)):
        simba.mic.toggle = lambda purpose="command", a=answer: purpose == "confirm" and simba._result("confirm", a)
        simba.handle("put the computer to sleep", "voice"); wait(900)
        assert len(ran) == expected and not simba.pending and not simba.busy


def test_stop_everything_cancels_the_rest(simba, monkeypatch):
    monkeypatch.setattr(commands.os, "startfile", lambda *a: None, raising=False)
    simba.handle("open notepad and type hello and press enter"); wait(300)
    simba.handle("stop"); wait(2300)
    assert simba.typed == [] and not simba.busy


def test_open_and_type_and_enter(simba, monkeypatch):
    monkeypatch.setattr(commands.os, "startfile", lambda *a: None, raising=False)
    simba.handle("open notepad and type hello and press enter"); wait(2700)
    assert simba.typed == ["hello", "<enter>"] and not simba.pending


def test_open_and_start_typing_starts_dictation(simba, monkeypatch):
    monkeypatch.setattr(commands.os, "startfile", lambda *a: None, raising=False)
    simba.settings["dictation_engine"] = "local"
    simba.handle("open notepad and start typing"); wait(2400)
    assert simba.dictating and simba.typed == []
    simba._segment("The pump is fixed. Stop dictation.")
    assert simba.typed == ["The pump is fixed "] and not simba.dictating


def test_failure_stops_the_steps(simba, monkeypatch):
    monkeypatch.setattr(brains, "usable", lambda s: [])
    simba.handle("open qwertyapp and type secret"); wait(500)
    assert simba.typed == [] and "stopped there" in last(simba) and simba.mascot.flash == "error"


def test_notes_windows_typing_and_wrong_window(simba, monkeypatch):
    simba.start_dictation("notes"); simba._segment("um hello full stop"); simba.stop_dictation()
    assert "hello." in simba.session.path.read_text()
    simba.start_dictation("type")
    assert simba.typed == ["<windows h>"]
    simba._result("stop_windows", "")
    assert simba.typed == ["<windows h>"] * 2
    simba.start_dictation("type", engine="local")
    monkeypatch.setattr(keys, "foreground", lambda: 99)
    simba._segment("secret words")
    assert "secret words " not in simba.typed and not simba.dictating


def test_no_text_box_offers_notepad(simba, monkeypatch):
    opened = []
    monkeypatch.setattr(keys, "WIN", True); monkeypatch.setattr(keys, "text_box", lambda: False)
    for name in ("focus_last", "remember_window"):
        monkeypatch.setattr(keys, name, lambda: None)
    monkeypatch.setattr(keys, "foreground", lambda: 1); monkeypatch.setattr(keys, "held", lambda vk: False)
    monkeypatch.setattr(keys, "idle_seconds", lambda: 0); monkeypatch.setattr(keys, "full_screen", lambda: False)
    monkeypatch.setattr(dictating_module.os, "startfile", opened.append, raising=False)
    simba.handle("start dictation")
    assert "Notepad" in simba.pending.text
    simba.resolve(True); wait(1800)
    assert opened == ["notepad.exe"] and simba.dictating


def test_missing_key_offers_local(simba):
    simba.settings["dictation_engine"] = "groq"
    simba.start_dictation("type")
    assert "Groq key" in simba.pending.text
    simba.resolve(True); wait(80)
    assert simba.dictating and simba.session.engine == "local" and simba.settings["dictation_engine"] == "groq"


def test_conversation_and_rest(simba):
    heard = iter(["what time is it", "", "stop listening"])
    def toggle(purpose="command"):
        simba.mic.state.emit("listening")
        QTimer.singleShot(30, lambda: (simba.mic.result.emit(purpose, next(heard, "")), simba.mic.state.emit("idle")))
    simba.mic.toggle = toggle
    simba.handle("keep listening"); assert simba.conversation
    wait(2500)
    assert not simba.conversation and any("It's" in h["content"] for h in simba.history)
    simba.settings["rest_minutes"] = .004
    simba.start_conversation(); wait(1200)
    assert not simba.conversation and "rest" in simba.caption


def test_shortcuts(simba):
    talked = []
    simba.talk = lambda: talked.append(1)
    simba._watch_keys()
    press = lambda *vks: [simba.keyboard.event(v, True) for v in vks] and (simba._watch_keys(), [simba.keyboard.event(v, False) for v in vks], simba._watch_keys())
    simba.talk = lambda: talked.append(1)
    simba.keyboard.event(0xA3, True); assert simba.keyboard.event(0x20, True)        # hidden from other apps
    assert simba.keyboard.pressed("listen")
    simba.keyboard.event(0x20, False); simba.keyboard.event(0xA3, False)
    press(0xA3, 0x48); assert simba.hidden
    press(0xA3, 0x48); assert not simba.hidden
    simba.busy = True; press(0xA3, 0x08); assert not simba.busy                      # stop everything


def test_hold_and_double_press(simba):
    down = lambda: (simba.keyboard.event(0xA3, True), simba.keyboard.event(0x42, True))
    up = lambda: (simba.keyboard.event(0x42, False), simba.keyboard.event(0xA3, False))
    down(); wait(550); assert simba.dictating and simba.session.engine == "local"
    up(); wait(100); assert not simba.dictating
    wait(500)
    for _ in range(2):
        down(); wait(80); up(); wait(80)
    assert simba.dictating
    wait(500); down(); wait(80); up(); wait(80); assert not simba.dictating


def test_hide_minimise_and_come_back(simba):
    simba.handle("hide"); assert simba.hidden and not simba.mascot.isVisible()
    simba._heard("make folder Unseen"); assert simba.quick.isVisible()              # still works while hidden
    simba.cancel_quick()
    simba.handle("come back"); assert simba.mascot.isVisible()
    simba.handle("minimise"); assert simba.hidden and simba.taskbar.isVisible()
    simba.taskbar.showNormal(); wait(50); assert not simba.hidden and simba.mascot.isVisible()


def test_brain_errors_are_explained(simba, monkeypatch):
    simba.settings["brains"] = [{"name": "Groq", "url": "http://groq", "model": "m", "key": "k"}]; simba.settings["active"] = "Groq"
    monkeypatch.setattr(agent, "post", lambda *a: (_ for _ in ()).throw(RuntimeError("error 401: bad key from groq")))
    simba.handle("write me a poem"); wait(300)
    assert not simba.busy and "refused the key" in simba.pending.text
    simba.resolve(False)


def test_reminder_does_not_block(simba):
    reminders.add(reminders.datetime.now() - reminders.timedelta(seconds=1), "tea"); wait(1300)
    assert simba.alerts and "tea" in simba.alerts[0].text()
    simba.alerts[0].button(QMessageBox.Ok).click(); wait(50); assert not simba.alerts


def test_learns_from_a_correction(simba):
    simba._heard("open the true nas page"); simba.quick.setText("open the TrueNAS page"); simba._typed("")
    simba.submit_quick()
    assert "true nas = TrueNAS" in simba.settings["words"]


def test_settings_save_and_check(simba):
    simba.open_settings("Shortcuts"); w = simba.settings_window; w.show()
    assert w.pages.currentIndex() == w.where["Shortcuts"][1]
    listen = w.keys["listen_key"]
    assert "normal typing" in w.add_shortcut(listen, "a") and "already used" in w.add_shortcut(listen, "ctrl+b")
    assert "Excel" in w.add_shortcut(listen, "lctrl+space") and listen.combos == ["rctrl+space", "lctrl+space"]
    w.capture(listen)
    simba.keyboard.down = {0x78}; wait(60); simba.keyboard.down = set(); wait(60)
    assert listen.combos[-1] == "f9" and not listen.add_button.isVisible()
    listen.remove("rctrl+space")
    w.sense.bar.setValue(62); w.text_size.setCurrentIndex(3); w.glow.bar.setValue(150); w.save()
    assert w.saved.text() == "Saved." and simba.settings["listen_key"] == ["lctrl+space", "f9"]
    assert config.load()["wake_sensitivity"] == .62 and config.load()["glow"] == 150
    w.check(); wait(400); assert "Brain: none set up" in w.report.text()
    w.close(); wait(50); assert simba.settings_window is None


@pytest.mark.parametrize("size, text", [((620, 400), 14), ((900, 640), 14), ((1600, 1000), 20)])
def test_settings_fit_every_size(simba, app, size, text):
    app.setStyleSheet(style(text))
    simba.open_settings(); w = simba.settings_window; w.resize(*size)
    for name in w.where:
        w.go_to(name); wait(10)
        scroll = w.pages.currentWidget()
        assert scroll.widget().width() <= scroll.viewport().width() + 1, f"{name} is cut off at {size}"


def test_voice_training_window(simba, monkeypatch):
    from simba.ui import trainer
    from simba.voice import training
    monkeypatch.setattr(trainer.QTimer, "singleShot", staticmethod(lambda ms, f: f()))
    monkeypatch.setattr(training, "train", lambda *a, **k: {"total": 10, "before": 5, "after": 9, "false": 0, "saved": True})
    simba.mic._open = lambda: True
    t = trainer.Trainer(simba, .5); t._begin()
    for _ in range(900):
        if simba.mic.tap is None:
            break
        simba.mic.tap(np.full(1280, .2, np.float32))
    for _ in range(500):
        wait(50)
        if "After" in t.words.text():
            break
    assert "heard 9 of 10" in t.words.text() and simba.mic.tap is None
    t.close()


def test_old_settings_move_over(app):
    config.FILE.write_text('{"wake_engine": "sherpa", "wake_sensitivity": 0.93, "url": "https://api.groq.com/openai/v1", "model": "m", "key": "k", "call_me": "Boss"}')
    s = brains.migrate(config.load())
    assert s["wake_engine"] == "simba" and s["wake_sensitivity"] == .5 and s["call_me"] == "Boss" and s["active"] == "Groq"
    config.FILE.write_text("broken{"); assert config.load()["voice"] is True


def test_phone_is_careful(simba):
    handle = simba._from_phone([])
    assert "only at the PC" in handle("type hello", lambda *a: True)
    assert "only at the PC" in handle("close chrome", lambda *a: True)
    assert "GB free" in handle("disk space", lambda *a: True)


def test_saving_twice_changes_nothing(simba):
    simba.settings["pitch"], simba.settings["wake_sensitivity"], simba.settings["scale"] = 1.15, .57, .85
    before = dict(simba.settings)
    for _ in range(2):
        simba.open_settings(); simba.settings_window.save(); simba.settings_window.close(); wait(30)
    assert {k: simba.settings[k] for k in ("pitch", "wake_sensitivity", "scale", "end_pause", "interrupt_seconds", "voice_speed", "voice_volume", "mic_volume", "listen_key", "voice_name", "voice_engine")} == \
        {k: before.get(k, config.DEFAULTS[k]) for k in ("pitch", "wake_sensitivity", "scale", "end_pause", "interrupt_seconds", "voice_speed", "voice_volume", "mic_volume", "listen_key", "voice_name", "voice_engine")}


def test_group_titles_open_their_first_page(simba):
    from PySide6.QtCore import Qt
    simba.open_settings(); w = simba.settings_window; w.show(); wait(50)
    for group, names in w.MENU:
        item = w.menu.item(w.where[names[0]][0] - 1)
        assert item.text() == group
        w.menu.scrollToItem(item); wait(10)
        QTest.mouseClick(w.menu.viewport(), Qt.LeftButton, Qt.NoModifier, w.menu.visualItemRect(item).center())
        assert w.pages.currentIndex() == w.where[names[0]][1]
        for name in names:
            w.go_to(name)
            assert w.pages.currentIndex() == w.where[name][1] and w.menu.currentRow() == w.where[name][0]
