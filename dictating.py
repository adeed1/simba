"""Dictation into any app, and note taking."""
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import QTimer
from simba.core import dictation
from simba.tools.folders import real as real_folder
from simba.windows import keys

HOSTS = {"groq": "api.groq.com", "gemini": "generativelanguage.googleapis.com"}
ENGINE_NAMES = {"windows": "Windows", "local": "Local Whisper", "groq": "Groq", "gemini": "Gemini"}


@dataclass
class Session:
    mode: str                       # "type" or "notes"
    engine: str
    target: int = 0                 # the window we may type into
    hold: bool = False
    active: bool = True
    began: float = 0.0
    typed: int = 0                  # length of the last piece, for "delete that"
    path: Path | None = None


class Dictating:
    def start_dictation_parts(self):
        self.session = None
        self.mic.segment.connect(self._segment)

    @property
    def dictating(self):
        return bool(self.session and self.session.active)

    def cloud(self, engine):
        """A function that turns sound into text with Groq or Gemini."""
        settings = dict(self.settings)
        dictation.find_brain(settings, HOSTS[engine])              # complain now if there is no key
        send = getattr(dictation, engine)
        return lambda audio: send(audio, settings)

    def start_dictation(self, mode, hold=False, free=False, checked=False, engine=None):
        if self.dictating or self.pending:
            return
        if self.settings["mic_muted"]:
            self.say_muted()
            return
        engine = engine or self.settings["dictation_engine"]
        if engine == "windows" and (mode == "notes" or hold or free):
            engine = "local"                 # Windows typing cannot fill a file or follow your keys
        keys.focus_last()
        if mode == "type" and not (hold or free or checked) and keys.WIN:
            place = keys.text_box()
            if place is False:
                self.ask_user("I can't see anywhere to type. Shall I open Notepad?", self.open_notepad)
                return
            if place is None:
                self.ask_user("I can't tell if your cursor is in a text box. Type there anyway?",
                              lambda: self.start_dictation(mode, checked=True))
                return
        self.speaker.stop()
        session = self.session = Session(mode, engine, keys.foreground(), hold, began=time.monotonic())
        self.note(new=True, heard="(dictation)", engine=ENGINE_NAMES[engine])
        try:
            if engine == "windows":
                self.mic.cancel()
                keys.press("windows h")
                self.mic.set_override(["stop dictation", "simba stop"])      # listen for the stop words
                return
            local = self.settings["whisper_model"]
            transcribe = self.cloud(engine) if engine in HOSTS else lambda audio: self.mic.transcribe(audio, local)
            if not self.mic.start_dictation(transcribe, hold):
                raise RuntimeError("no microphone")
        except Exception as error:
            session.active = False
            if "key first" in str(error):
                self.ask_user(f"Sorry, I need your {ENGINE_NAMES[engine]} key. Shall I use Local Whisper this time?",
                              lambda: self.start_dictation(mode, checked=True, engine="local"))
            else:
                self.notice(f"I couldn't start dictation: {error}")
            return
        if mode == "notes":
            session.path = self._notes_folder() / f"Notes {datetime.now():%Y-%m-%d %H%M%S}.txt"
            self.notes.clear()
            self.notes.show()

    def open_notepad(self):
        try:
            os.startfile("notepad.exe")
        except (OSError, AttributeError) as error:
            self.notice(f"I couldn't open Notepad: {error}")
            return
        QTimer.singleShot(1500, lambda: (keys.remember_window(), self.start_dictation("type", checked=True)))

    def stop_dictation(self, discard=False, by_voice=False):
        if not self.dictating:
            return
        self.session.active = False
        self.gesture.free = False
        if self.session.engine == "windows":
            self.mic.set_override(None)
            keys.focus_last()
            try:
                keys.press("windows h")
            except RuntimeError:
                pass
            if by_voice:                      # remove the spoken words, only if they really are at the end
                QTimer.singleShot(1500, lambda: keys.remove_trailing(dictation.STOP))
        else:
            self.mic.stop_dictation(discard)
        if self.session.mode == "notes":
            self.notice("Notes are saved in Documents, Simba Notes.")

    @staticmethod
    def _notes_folder():
        folder = real_folder("Documents/Simba Notes")
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    @staticmethod
    def _write(path, text):
        with path.open("a", encoding="utf-8") as file:
            file.write(f"[{datetime.now():%H:%M}] {text}\n")

    def _segment(self, raw):
        """One finished piece of speech."""
        session = self.session
        if not session:
            return
        self.note(heard=raw)
        stop = dictation.STOP.search(raw)
        if stop:                                                   # never type the stop command itself
            self.stop_dictation()
            raw = raw[:stop.start()]
        if session.mode == "type" and re.sub(r"[^a-z ]", "", raw.lower()).strip() == "delete that":
            if session.typed and keys.foreground() == session.target:
                for _ in range(session.typed):
                    keys.press("backspace")
            session.typed = 0
            return
        text = dictation.tidy(raw, self.settings["words"])
        if not text:
            return
        if session.mode == "notes":
            self._write(session.path, text)
            self.notes.appendPlainText(f"[{datetime.now():%H:%M}] {text}")
        elif keys.foreground() != session.target:                  # never type into a different window
            self._write(self._notes_folder() / "Unfinished dictation.txt", text)
            self.stop_dictation()
            self.notice("You changed windows, so I stopped. The last words are in Simba Notes.")
        else:
            out = text if text.endswith("\n") else text + " "
            try:
                keys.type_text(out)
                session.typed = len(out)
            except RuntimeError as error:
                self.stop_dictation()
                self.notice(f"I couldn't type: {error}")
