"""Version 1.2: the message card, muting, not interrupting himself, echo test, gear, volume and themes."""
import time
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication
from simba import config
from simba.core.commands import Step, parse
from simba.ui import theme
from simba.voice import echo_test, own_voice
from simba.voice.audio import RATE
from simba.voice.microphone import Microphone
from simba.voice.speaker import Speaker
from conftest import wait


def listening_forever(a):
    def toggle(purpose="command", resume=False):
        a.mic.state.emit("listening")
    a.mic.toggle = toggle


def test_answer_stays_on_the_card_in_a_silent_conversation(simba):
    wait(1500)                                       # past the start-up greeting
    listening_forever(simba)
    simba.settings["voice"] = False
    simba.start_conversation()
    simba._result("talk", "what time is it")
    wait(1500)
    assert simba.mic_state == "listening" and "It's" in simba.mascot.caption and simba.mascot.mood == "listening"
    assert simba.quick.isVisible() and simba.quick.placeholderText() == "You said: what time is it" and not simba.quick.text()


def test_card_without_conversation_and_long_answers_stay_longer(simba):
    simba.settings["voice"] = False
    simba.handle("what time is it"); wait(400)
    assert "It's" in simba.mascot.caption and 5 < simba.answer_until - time.monotonic() < 6.1
    simba.show_answer("word " * 80); assert simba.answer_until - time.monotonic() > 15
    simba.mic.toggle = lambda *a, **k: None; simba.talk(); assert simba.answer_until == 0       # a new request takes over


def test_mute_closes_the_microphone(simba):
    calls = []
    simba.mic.toggle = lambda purpose="command", resume=False: calls.append(purpose)
    simba.handle("mute the mic")
    assert simba.settings["mic_muted"] and simba.mic.muted and simba.mascot.muted and config.load()["mic_muted"]
    assert simba.mic._open() is False and simba.mic.status == "Muted" and simba.mic.source is None
    simba.talk(); simba.start_conversation(); simba.start_dictation("type")
    assert not calls and not simba.conversation and not simba.dictating and "muted" in simba.answer
    simba._tick(); assert simba.tray.mood == "muted"
    menu = simba._menu(); item = next(x for x in menu.actions() if x.text() == "Mute microphone")
    assert item.isChecked()
    simba.mic._open = lambda: True
    item.trigger(); assert not simba.settings["mic_muted"] and not simba.mic.muted and not simba.mascot.muted


def test_mute_shortcut_and_words():
    assert parse("mute the microphone") == Step("mic", {"mode": "mute"}) and parse("unmute the mic") == Step("mic", {"mode": "unmute"})
    assert parse("mute").name == "volume"                       # plain "mute" is still the PC's sound


@pytest.mark.parametrize("heard, own", [
    ("here are the headlines for today", True), ("the weather will be fine", True), ("Thank you.", True), ("", True),
    ("headlines", True), ("stop", False), ("Simba stop", False), ("wait what about Perth", False),
    ("open the camera please", False), ("here are the head lines for to day", True), ("[Music]", True),
    ("[BLANK_AUDIO]", True), ("(inaudible)", True), ("[Music] stop", False)])
def test_knows_his_own_words(heard, own):
    said = "Here are the headlines for today. The weather will be fine and sunny across the state."
    assert own_voice.is_own(heard, said) == own


def talking(said, transcript, check=True, headset=False):
    """A microphone while Simba is talking and some speech reaches it."""
    QApplication.instance() or QApplication([])
    speaker = Speaker(); mic = Microphone(speaker)
    mic.check_own, mic.headset, mic.need, mic.interrupt = check, headset, .3, True
    mic.opened_at, mic.loudest = time.monotonic(), 1.0
    mic._speech = lambda detector, chunk: True
    mic.transcribe = lambda audio, model: transcript
    speaker.saying, speaker.play_started = said, time.monotonic() - 1
    speaker.play_until = speaker.play_started + 60
    speaker.reference = np.zeros(RATE * 60, np.float32)
    ducked, stopped, heard = [], [], []
    speaker.duck = ducked.append
    speaker.stop = lambda: stopped.append(1)
    if not headset:
        mic.echo = type("Echo", (), {"process": lambda self, chunk, *a: chunk})()
    mic.interrupted.connect(lambda: heard.append(1))
    for _ in range(20):
        mic.process(np.full(1280, .2, np.float32), time.monotonic())
    wait(300)
    return mic, ducked, stopped, heard


def test_his_own_voice_does_not_stop_him():
    _mic, ducked, stopped, heard = talking("the markets were steady this afternoon", "markets were steady")
    assert ducked[:2] == [True, False] and not stopped and not heard


def test_your_voice_does():
    mic, ducked, stopped, heard = talking("the markets were steady this afternoon", "stop please")
    assert ducked[0] is True and stopped and heard and len(mic.preroll) >= 8      # your words are kept


def test_no_check_with_a_headset_or_when_unticked():
    for kwargs in ({"headset": True}, {"check": False}):
        _mic, ducked, stopped, heard = talking("markets", "markets", **kwargs)
        assert stopped and heard and not ducked


def test_his_own_name_does_not_wake_him():
    mic, _ducked, _stopped, heard = talking("Hi, I am Simba", "hi I am")
    before = len(heard); mic.engine = object(); mic._on_wake(); assert len(heard) == before


@pytest.mark.parametrize("delay, gain", [(.08, .4), (.25, .1), (.5, .8)])
def test_echo_measurement(delay, gain):
    played = echo_test.signal(RATE)
    offset = .05
    recorded = np.random.default_rng(1).normal(0, .003, 2 * RATE).astype(np.float32)
    at = int((delay - offset) * RATE)
    recorded[at:at + len(played)] += gain * played
    found, loud = echo_test.measure(played, recorded, offset)
    assert abs(found - delay) < .005 and abs(loud - .5 * gain) < .08
    assert echo_test.measure(played, np.random.default_rng(2).normal(0, .003, 2 * RATE), offset)[0] is None


def test_echo_button_and_greying(simba):
    simba.mic._open = lambda: True; simba.mic._close_if_unused = lambda: None
    simba.speaker.play = lambda rate, audio: setattr(simba.speaker, "play_started", time.monotonic())
    simba.settings["interrupt"] = True
    simba.open_settings("Conversation"); w = simba.settings_window
    assert w.own_check.isChecked() and w.echo_button.isEnabled()
    w.audio_out.setCurrentIndex(1); assert not w.own_check.isEnabled() and not w.echo_button.isEnabled()
    w.audio_out.setCurrentIndex(0); w.echo_button.click()
    for _ in range(30):
        if simba.mic.tap: simba.mic.tap(np.zeros(1280, np.float32))
    assert "hardly hears" in w.echo_note.text() and simba.mic.tap is None
    w._echo_result(.21, .3); w.save(); assert simba.settings["echo_delay"] == .21 and simba.speaker.echo_delay == .21


def test_one_volume_in_two_places(simba):
    tones = []
    simba.speaker.tone = lambda *a: tones.append(simba.speaker.volume)
    simba.open_settings("Sound"); w = simba.settings_window
    w.sound_volume.bar.setValue(60); assert w.volume.value() == 60
    w.volume.bar.setValue(120); assert w.sound_volume.value() == 120
    w.sound_volume.bar.sliderReleased.emit(); assert tones == [1.2]
    w.save(); assert simba.settings["voice_volume"] == 1.2


def test_gear_opens_settings(simba):
    simba.open_chat(); simba.chat.gear.click()
    assert simba.settings_window is not None and simba.settings_window.isVisible()


def test_themes(simba):
    def contrast(a, b):
        def light(c):
            v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            v = [x / 12.92 if x <= .04 else ((x + .055) / 1.055) ** 2.4 for x in v]
            return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
        hi, lo = sorted((light(a), light(b)), reverse=True)
        return (hi + .05) / (lo + .05)
    for colours in (theme.DARK, theme.LIGHT):
        for text in ("ink", "soft", "heading"):
            for behind in ("paper", "panel"):
                assert contrast(colours[text], colours[behind]) >= 4.5, (text, behind, colours[behind])
        assert contrast(colours["ink"], colours["mine"]) >= 4.5
    simba.open_settings(); w = simba.settings_window
    for name, paper in (("light", theme.LIGHT["paper"]), ("dark", theme.DARK["paper"])):
        w.theme.setCurrentIndex(w.theme.findData(name)); w.save()
        assert paper in QApplication.instance().styleSheet() and w.menu.item(0).foreground().color().name() == theme.current["heading"]
    assert theme.style(14, "system")


@pytest.mark.parametrize("text, combo", [("Right Ctrl + Space", "rctrl+space"), ("ctrl+space", "ctrl+space"),
    ("Control Space", "ctrl+space"), ("left control + b", "lctrl+b"), ("l ctrl b", "lctrl+b"), ("R-Ctrl + H", "rctrl+h"),
    ("Windows + F9", "win+f9"), ("Page Up", "pageup"), ("", "")])
def test_typing_a_shortcut(text, combo):
    from simba.windows import hotkeys
    assert hotkeys.typed(text) == combo
    if combo:
        assert hotkeys.typed(hotkeys.pretty(combo)) == combo


def test_editing_shortcuts_in_settings(simba):
    simba.open_settings("Shortcuts"); w = simba.settings_window; listen = w.keys["listen_key"]
    box = listen.boxes[0]; assert box.text() == "Right Ctrl + Space"
    box.setText("Ctrl + Space"); box.editingFinished.emit()
    assert listen.combos == ["ctrl+space"] and box.text() == "Ctrl + Space" and "Excel" in w.key_note.text()
    box.setText("Left Ctrl + Space"); w.save(); assert simba.settings["listen_key"] == ["lctrl+space"]
    w.theme.setCurrentIndex(w.theme.findData("light"))
    box.setText("banana"); w.save()
    assert "not saved: banana" in w.saved.text() and simba.settings["listen_key"] == [] and simba.settings["theme"] == "light"
    assert box.text() == "banana" and w.pages.currentIndex() == w.where["Shortcuts"][1]
    box.setText("Right Ctrl + B"); w.save(); assert "already used" in w.key_note.text()
    box.setText("Right Ctrl + Space")
    listen.type_button.click(); listen.boxes[-1].setText("F8"); w.save()
    assert simba.settings["listen_key"] == ["rctrl+space", "f8"]
    listen.boxes[0].setText(""); w.save(); assert simba.settings["listen_key"] == ["f8"]


@pytest.mark.parametrize("combo", ["ctrl", "shift", "alt", "lctrl", "lshift", "win", "lwin"])
def test_busy_keys_alone_are_refused(combo):
    from simba.windows import hotkeys
    assert hotkeys.problem(combo) and not hotkeys.problem("rctrl")


def test_one_key_overlapping_two_keys():
    from simba.windows import hotkeys
    assert hotkeys.overlap("rctrl", "rctrl+space") and hotkeys.overlap("f9", "f9+a") and not hotkeys.overlap("f9", "rctrl+space")


@pytest.mark.parametrize("saved", [{"hold_key": ["rctrl"]}, {"listen_key": ["rctrl+space", "ctrl+space"]},
                                   {"listen_key": ["rctrl+space", "lctrl+space"], "talk_key": ["ctrl+space"]}])
def test_save_works_whatever_shortcuts_you_already_have(simba, saved):
    simba.settings.update(saved)
    simba.open_settings("General"); w = simba.settings_window
    w.theme.setCurrentIndex(w.theme.findData("light")); w.save()
    assert simba.settings["theme"] == "light" and config.load()["theme"] == "light"
    assert w.pages.currentIndex() == w.where["General"][1] and w.saved.text().startswith("Saved")
    assert all(simba.settings[k] == v for k, v in saved.items())          # nothing you had was thrown away
