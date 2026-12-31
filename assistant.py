"""Brings everything together: Simba himself, his windows, and what happens to each request."""
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox
from simba.core.replies import speakable
from simba.core import agent, backup, brains, commands, dictation, errors, news, reminders, replies, report
from simba.features.asking import Asking, answer_of
from simba.features.dictating import Dictating
from simba.features.listening import Listening
from simba.features.mascot_control import MascotControl
from simba.features.shortcuts import Shortcuts
from simba.features.voice_control import VoiceControl
from simba.features.phone import Phone
from simba.ui.brains import BrainSettings
from simba.ui.cleanup import Cleanup
from simba.ui.mascot import Mascot
from simba.ui.settings import SettingsWindow
from simba.ui.theme import style
from simba.ui.tray import Tray
from simba.ui.windows import Chat, History, Notes, QuickBox, TaskbarButton
from simba.voice.microphone import Microphone
from simba.voice.cloud import Cloud
from simba.voice.engines import piper
from simba.voice.speaker import Speaker
from simba.voice.wake_model import VOICE_FILE
from simba.windows import hotkeys, keys


@dataclass
class Entry:
    """One line of "What I heard"."""
    at: str = ""
    heard: str = ""
    did: str = ""
    engine: str = ""
    stopped: str = ""
    asked: str = ""
    took: float | None = None


class Bridge(QObject):
    """Carries results from worker threads to the window thread."""
    replied, failed = Signal(int, str), Signal(int, str)
    asked = Signal(object)
    morning = Signal(str)


def log(text):
    try:
        agent.log(text)
    except OSError:
        pass


class Assistant(QObject, Asking, Listening, Dictating, Phone, VoiceControl, MascotControl, Shortcuts):
    def __init__(self, settings):
        super().__init__()
        self.settings = brains.migrate(settings)
        self.cleanup = Cleanup(self)
        self.busy, self.job, self.began, self.after = False, 0, 0.0, None
        self.history, self.entries = [], deque(maxlen=100)
        self.caption, self.caption_until = "", 0.0
        self.offered, self.alerts = {}, []
        self.capturing = self.esc_down = False            # choosing a shortcut; Esc held
        self.keys_down = {}
        self.hidden, self.auto_hidden, self.was_away = False, False, False
        self.settings_window = None
        self.last_said, self.last_request = "", ""
        self.answer, self.answer_until = "", 0.0          # kept on his message card long enough to read
        self.last_active, self.listen_tap = time.monotonic(), -9.0

        self.bridge = Bridge()
        self.bridge.replied.connect(self._replied)
        self.bridge.failed.connect(self._failed)
        self.bridge.asked.connect(self.show_question)
        self.bridge.morning.connect(self._morning_news)

        self.speaker, self.quick, self.chat, self.notes = Speaker(), QuickBox(), Chat(), Notes()
        self.mic = Microphone(self.speaker)
        self.mascot = Mascot(self.settings)
        self.history_window = History(self.entries)
        self.gesture, self.keyboard = hotkeys.Gesture(), hotkeys.Keyboard()
        self.start_asking(); self.start_listening_parts(); self.start_dictation_parts(); self.start_phone_parts()

        self.speaker.started.connect(self.mascot.wave)
        self.mic.interrupted.connect(self._note_wake)
        self.mic.decided.connect(lambda outcome: log(f"INTERRUPT {outcome}"))
        self.speaker.failed.connect(self.notice)
        self.chat.submitted.connect(self._from_chat)
        self.chat.mic_pressed.connect(self.talk)
        self.chat.brain_pressed.connect(self.brain_settings)
        self.chat.settings_pressed.connect(self.open_settings)
        self.mascot.clicked.connect(self.talk)
        self.mascot.double_clicked.connect(self.open_chat)
        self.mascot.menu_wanted.connect(lambda at: self._menu().exec(at))
        self.mascot.entered.connect(self._greet_mouse)

        self.menu = QMenu()
        self.menu.aboutToShow.connect(lambda: self._fill(self.menu))
        self.tray = Tray(self.mascot.frames[20], self.menu)
        self.tray.toggled.connect(self.toggle_hidden)
        self.tray.show()
        self.taskbar = TaskbarButton(self.tray.icons["idle"])
        self.taskbar.restored.connect(lambda: self.show_mascot(quiet=True))

        self.show_brain()
        self.mic.muted = self.mascot.muted = self.settings["mic_muted"]
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self._windows_theme_changed)
        self.apply_voice(); self.apply_shortcuts()
        self.keyboard.start()
        if self.settings["start_hidden"]:
            self.hide_mascot(quiet=True)
        else:
            self.mascot.show()
        self.timers = {}
        for interval, action in ((40, self._tick), (30, self._watch_keys), (1000, self._every_second)):
            timer = self.timers[action.__name__] = QTimer(self, interval=interval)
            timer.timeout.connect(action)
            timer.start()
        QTimer.singleShot(1200, self._greet)
        QTimer.singleShot(1500, self.apply_listening)
        QTimer.singleShot(2000, self.apply_telegram)
        QTimer.singleShot(20000, self._weekly_backup)

    # ---------------------------------------------------------------- requests
    def handle(self, text, source="typed"):
        """Do what was asked. Returns False if Simba is still busy with something else."""
        if self.pending:                                    # a typed yes or no answers the question
            verdict = answer_of(text)
            if verdict is not None:
                self.resolve(verdict)
                return True
        step = commands.parse(text, typed=source == "typed")
        if isinstance(step, commands.Step) and step.name == "everything":
            self.note(new=source == "typed", heard=text, did="stopped everything")
            self.stop_everything()
            return True
        if self.busy:
            self.say_caption("One thing at a time. Say stop to cancel.", 3)
            return False
        self.note(new=source == "typed", heard=text)
        self.chat.add(text, mine=True)
        self.history.append({"role": "user", "content": text})
        del self.history[:-40]
        if isinstance(step, commands.Step) and step.name in commands.OWN:
            self.note(did=" ".join([step.name] + list(step.args.values())).strip())
            self._own_action(step)
            return True
        self.last_request = text
        self.answer_until = 0.0
        if step is None and not brains.usable(self.settings):
            self._finish("I don't know that command. Type help to see what I can do without a brain.", ok=False)
            return True
        self._start(step)
        return True

    def _start(self, step):
        self.busy, self.began = True, time.monotonic()
        self.job += 1
        job, history, settings = self.job, list(self.history), dict(self.settings)
        cancelled = lambda: job != self.job
        slow = step is None or getattr(step, "name", "") in ("steps", "research", "news", "install_app")
        if self.settings["acknowledge"] and slow:
            self.say_caption(replies.pick("thinking" if step is None else "start") + "…", 3)
        last = step.steps[-1] if isinstance(step, commands.Step) and step.name == "steps" and step.steps else None

        def work():
            try:
                reply = commands.run(step, self.confirm, cfg=settings, cancelled=cancelled) if step is not None else None
                if reply is None:
                    reply = brains.ask(settings, history, self.confirm, cancelled) if brains.usable(settings) \
                        else "I can't find that app."
            except Exception as error:
                self.bridge.failed.emit(job, str(error))
            else:
                self.bridge.replied.emit(job, str(reply))
        self.after = last if isinstance(last, commands.Step) and last.name in commands.OWN else None
        threading.Thread(target=work, daemon=True).start()

    def _own_action(self, step):
        """Things Simba does with himself."""
        if step.name == "mic":
            self.quick.hide()
            self.set_mic_muted(step.args["mode"] == "mute")
            return
        if step.name == "correct":
            self._correct(step.args["text"])
            return
        mode = step.args["mode"]
        if step.name == "dictation":
            self.quick.hide()
            self.stop_dictation() if mode == "stop" else self.start_dictation(mode)
        elif step.name == "conversation":
            self.quick.hide()
            if mode == "start":
                self.start_conversation()
            elif self.conversation:
                self.end_conversation()
            else:
                self.speaker.stop(); self.mic.cancel()
        elif step.name == "again":
            self.quick.hide()
            self._say_again()
        elif step.name in ("pace", "loudness"):
            self.quick.hide()
            self._change_voice(step.name, mode)
        else:
            {"hide": self.hide_mascot, "show": self.show_mascot, "minimize": self.minimize_mascot}[mode]()

    def _replied(self, job, text):
        if job != self.job:
            return                                          # it was stopped meanwhile
        after, self.after = self.after, None
        failed = text.startswith(("It failed", "That didn't work", "I can't", "I couldn't")) or "So I stopped there." in text
        if after and not failed:
            self.busy = False
            self.note(did=text, took=time.monotonic() - self.began)
            self.chat.add(text)
            if after.name == "dictation" and after.args["mode"] == "type":
                keys.remember_window()
                self.start_dictation("type", checked=True)  # we have just opened the place to type
            else:
                self._own_action(after)
        else:
            self._finish(text, ok=not failed)

    def _finish(self, text, ok=True):
        took = time.monotonic() - self.began if self.busy else None
        self.busy = False
        self.note(did=text, took=took)
        self.history.append({"role": "assistant", "content": text})
        self.chat.add(text)
        self.mascot.react("done" if ok else "error")
        self.last_said = text
        self.chirp_due, self.idle_since = self.conversation, time.monotonic()
        self.show_answer(text)
        if self.settings["voice"]:
            self.speaker.say(speakable(text))
        else:
            self.mascot.wave(min(5, 1 + len(text) / 40))
        if self.hidden and not self.settings["voice"]:
            self.tray.showMessage("Simba", text[:250], self.tray.icons["idle"], 5000)

    def _failed(self, job, message):
        if job == self.job:
            self.busy = False
            self.note(did=f"failed: {message[:120]}", took=time.monotonic() - self.began)
            self._explain(message, force=True)

    def stop_everything(self):
        """Stop speaking, listening, dictating and anything that has not run yet."""
        self.job += 1                                       # makes running work give up at its next step
        self.busy = False
        self.stop_dictation(discard=True)
        if self.pending:
            self.resolve(False)
        self.conversation = False
        self.talk_timer.stop()
        self.cancel_quick()
        self.speaker.stop()
        self.say_caption(replies.pick("stopped"), 2)

    # ---------------------------------------------------------------- telling you things
    def note(self, new=False, **what):
        """Add to "What I heard"."""
        if new or not self.entries:
            self.entries.append(Entry(at=f"{datetime.now():%H:%M:%S}", stopped=self.mic.reason and f"stopped: {self.mic.reason}"))
            self.entries[-1].engine = {"local": "Local Whisper", "groq": "Groq", "gemini": "Gemini"}.get(
                self.settings["command_engine"], "") if what.get("heard") else ""
            self.mic.reason = ""
        for name, value in what.items():
            setattr(self.entries[-1], name, value)

    def say_caption(self, text, seconds):
        self.caption, self.caption_until = text, time.monotonic() + seconds

    def show_answer(self, text):
        """Put an answer on his card and leave it long enough to read, even while he listens again."""
        seconds = max(6.0, min(20.0, len(text) / 13))
        self.say_caption(text, seconds)
        self.answer, self.answer_until = text, time.monotonic() + seconds

    def announce(self, text, keep=False):
        """keep: a line he says often, so a paid voice makes it only once."""
        self.show_answer(text)
        if self.settings["voice"] and self.mic_state == "idle":
            self.speaker.say(text, keep)

    def notice(self, text):
        if errors.friendly(text)[0]:
            self._explain(text)
        else:
            self.chat.add(text)
            self.say_caption(text, 7)

    def _explain(self, message, force=False):
        """Say sorry in plain words and offer a fix, but do not nag about the same thing."""
        log(f"PROBLEM {message}")
        plain, action = errors.friendly(message)
        plain = plain or "Sorry, something went wrong. I saved the details in the log."
        now = time.monotonic()
        if not force and now - self.offered.get(plain, -999) < 60:
            return
        self.offered[plain] = now
        self.mascot.react("error")
        fixes = {"brains": self.brain_settings, "listening": lambda: self.open_settings("Sound"),
                 "voice": lambda: self.open_settings("Voice")}
        if action in fixes and not self.pending:
            self.ask_user(plain, fixes[action])
        else:
            self.chat.add(plain)
            self.announce(plain)

    def _weekly_backup(self):
        try:
            backup.weekly(self.settings)
        except OSError as error:
            log(f"PROBLEM weekly backup: {error}")

    def state(self):
        """Facts for the problem report."""
        mic, speaker = self.mic, self.speaker
        return [("Mood", self.current_mood()), ("Wake word", mic.status), ("Trained on my voice", VOICE_FILE.exists()),
                ("Microphone", mic.device_name or "Windows default"), ("Microphones", ", ".join(d.description() for d in QMediaDevices.audioInputs())),
                ("Loudest sound heard", round(mic.loudest, 4)), ("Sound format", f"{mic.fmt.sampleRate()} Hz, {mic.fmt.channelCount()} channels" if hasattr(mic, "fmt") else "not opened"),
                ("Speaker", speaker.device_name or "Windows default"), ("Speakers", ", ".join(d.description() for d in QMediaDevices.audioOutputs())),
                ("Voice engine", speaker.engine), ("Speech detector", "ready" if mic.detector else "loudness only"),
                ("Echo removal", "ready" if mic.echo else "not in use"), ("Hidden", self.hidden), ("Busy", self.busy)]

    def save_report(self):
        return report.save(self.settings, self.entries, self.state())

    def _name(self):
        name = self.settings["call_me"].strip()
        return f", {name}" if name else ""

    def _greet(self):
        today = datetime.now().date().isoformat()
        first = self.settings.get("last_day", "") != today
        self.settings["last_day"] = today
        self.settings.save()
        self.mascot.wave(3)
        if self.settings["morning"] and first and datetime.now().hour < 12:
            waiting = [r for r in reminders.show().splitlines() if " - " in r]
            hello = f"{replies.greeting()}{self._name()}!" + (f" You have {len(waiting)} reminders." if waiting else "")
            threading.Thread(target=lambda: self.bridge.morning.emit(
                hello + "\n" + news.headlines("australia")), daemon=True).start()
        else:
            self.announce(f"{replies.greeting()}{self._name()}!", keep=True)

    def _morning_news(self, text):
        if not self.busy:
            self.chat.add(text)
            self.announce(speakable(text))

    def _greet_mouse(self):
        if not self.busy and time.monotonic() > self.mascot.lively_until + 8:
            self.mascot.wave(1.6)

    def _every_second(self):
        if self.settings["light"] and time.monotonic() - self.last_active > 300:
            self.last_active = float("inf")                 # once, until something happens again
            self.mic.unload(); piper.unload()
        for reminder in reminders.due():
            self._remind(reminder["text"])
        away = keys.idle_seconds() > 600
        if self.was_away and not away and self.settings["welcome"] and not self.busy and not self.dictating:
            self.mascot.wave(3)
            self.announce(f"{replies.pick('back')}{self._name()}!", keep=True)
        self.was_away = away
        if self.settings["hide_fullscreen"] and not self.hidden:
            covered = keys.full_screen()
            if covered != self.auto_hidden:
                self.auto_hidden = covered
                self.mascot.setVisible(not covered)

    def _remind(self, text):
        text = f"Reminder{self._name()}: {text}"
        self.chat.add(text)
        self.announce(text)
        box = QMessageBox(QMessageBox.Information, "Simba reminder", text, QMessageBox.Ok)
        box.setTextFormat(Qt.PlainText)
        box.setWindowFlag(Qt.WindowStaysOnTopHint)
        box.setAttribute(Qt.WA_ShowWithoutActivating)
        box.finished.connect(lambda _code, b=box: self.alerts.remove(b))
        self.alerts.append(box)
        box.show()                                          # does not block the rest of Simba

    def _menu(self):
        menu = QMenu(self.mascot)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        self._fill(menu)
        return menu

    def _fill(self, menu):
        menu.clear()
        s = self.settings
        menu.addAction("Open chat", self.open_chat)
        menu.addAction("Type a quick message", self.toggle_quick)
        menu.addAction("Stop listening" if self.conversation or self.mic_state == "listening" else "Listen", self.talk)
        if not self.conversation:
            menu.addAction("Keep listening (conversation)", self.start_conversation)
        if self.dictating:
            menu.addAction("Stop dictation", self.stop_dictation)
        else:
            menu.addAction("Start dictation", lambda: self.start_dictation("type"))
            menu.addAction("Start taking notes", lambda: self.start_dictation("notes"))
        menu.addAction("Stop everything", self.stop_everything)
        mute = menu.addAction("Mute microphone", self.toggle_mute)
        mute.setCheckable(True); mute.setChecked(s["mic_muted"])
        menu.addSeparator()
        if self.hidden:
            menu.addAction("Show Simba", lambda: self.show_mascot(quiet=True))
        else:
            menu.addAction("Hide (keeps listening)", self.hide_mascot)
            menu.addAction("Minimise to the taskbar", self.minimize_mascot)
        for text, key, action in (("Speak replies", "voice", self._toggle_voice), ("Wake word", "wake_on", self._toggle_wake)):
            item = menu.addAction(text, action); item.setCheckable(True); item.setChecked(s[key])
        pick = menu.addMenu("Brain")
        for brain in s["brains"]:
            item = pick.addAction(brain["name"], lambda n=brain["name"]: self.use_brain(n))
            item.setCheckable(True); item.setChecked(brain["name"] == s["active"])
        pick.addAction("Add or edit brains", self.brain_settings)
        menu.addSeparator()
        menu.addAction("What I heard", self.show_history)
        menu.addAction("Settings", self.open_settings)
        menu.addAction("Quit Simba", QApplication.quit)

    def _bring(self, window):
        window.showNormal() if window.isMinimized() else window.show()
        window.raise_(); window.activateWindow()

    def open_chat(self):
        self.quick.hide()
        self._bring(self.chat)
        self.chat.input.setFocus()

    def _from_chat(self, text):
        if self.handle(text):
            self.chat.input.clear()

    def show_history(self):
        self.history_window.refresh()
        self._bring(self.history_window)

    def open_settings(self, page="General"):
        if self.settings_window is None:
            self.settings_window = SettingsWindow(self)
            self.settings_window.finished.connect(self._settings_closed)
        self.settings_window.go_to(page or "General")
        self._bring(self.settings_window)

    def _settings_closed(self, _result):
        self.settings_window.deleteLater()
        self.settings_window = None

    def brain_settings(self):
        BrainSettings(self.settings, lambda _cfg: self.settings.save()).exec()
        self.show_brain()

    def use_brain(self, name):
        self.settings["active"] = name
        self.settings.save()
        self.show_brain()

    def show_brain(self):
        self.chat.brain.setText("Brain: " + (self.settings["active"] or "none"))

    # ---------------------------------------------------------------- applying settings
    def _toggle_voice(self):
        self.settings["voice"] = not self.settings["voice"]
        self.speaker.stop()
        self.settings.save()

    def _note_wake(self):
        """Record why he woke, so false wake-ups can be traced in "What I heard" and the problem report."""
        if self.mic.woke_by:
            log(f"WOKE by {self.mic.woke_by}")
            self.note(new=True, heard="(woke up)", did=self.mic.woke_by)
            self.mic.woke_by = ""

    def _toggle_wake(self):
        self.settings["wake_on"] = not self.settings["wake_on"]
        self.settings.save()
        self.apply_listening()

    def apply_all(self):
        self.apply_theme()
        self.mascot.set_scale(self.settings["scale"])
        self.apply_voice(); self.apply_shortcuts(); self.apply_listening(); self.apply_telegram()

    def _windows_theme_changed(self, _scheme):
        self.apply_theme()

    def apply_theme(self):
        QApplication.instance().setStyleSheet(style(self.settings["text_size"], self.settings["theme"]))
        if self.settings_window:
            self.settings_window.recolour()

    def apply_hotwords(self):
        words = [w for _said, w in dictation.word_list(self.settings["words"]) if "\n" not in w]
        self.mic.hotwords = " ".join(["Simba"] + words)[:200]

    def apply_listening(self):
        s = self.settings
        changed = s["mic"] != self.mic.device_name
        self.mic.device_name, self.mic.model_name = s["mic"], s["whisper_model"]
        self.mic.live = s["live"] and not s["light"]
        self.mic.auto, self.mic.volume = s["mic_auto"], s["mic_volume"]
        self.mic.muted, self.mic.check_own = s["mic_muted"], s["own_voice_check"]
        try:
            self.mic.remote = Cloud(self.cloud(s["command_engine"])) if s["command_engine"] != "local" else None
        except RuntimeError as error:
            self.mic.remote = None
            self.notice(str(error))
        if changed:
            self.mic.reopen()
        self.mic.configure(s["detector"], s["detector_sensitivity"], s["interrupt"], s["audio_out"] == "headset",
                           s["interrupt_seconds"], s["end_pause"])
        self.apply_hotwords()
        self.mic.set_wake(s["wake_on"], s["wake_engine"], s["wake_phrases"], s["wake_sensitivity"])

