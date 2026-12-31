"""Hearing you: the quick box, wake word, conversation, and learning from corrections."""
import time
from PySide6.QtCore import QTimer
from simba.core import commands, dictation, teach
from simba.features.asking import answer_of


class Listening:
    def start_listening_parts(self):
        self.mic_state = "idle"
        self.conversation, self.idle_since, self.chirp_due = False, 0.0, False
        self.heard_text, self.quick_source = None, "typed"
        self.last_heard = ""
        self.words_until = 0.0
        self.empty_wakes = 0
        self.send_timer = QTimer(self, singleShot=True, interval=1500)
        self.send_timer.timeout.connect(self.submit_quick)
        self.talk_timer = QTimer(self, interval=200)
        self.talk_timer.timeout.connect(self._conversation_tick)
        self.mic.state.connect(self._mic_changed)
        self.mic.partial.connect(self.quick.setText)
        self.mic.heard.connect(self._heard)
        self.mic.result.connect(self._result)
        self.mic.interrupted.connect(self._called)
        self.mic.failed.connect(self.notice)
        self.quick.escaped.connect(self.cancel_quick)
        self.quick.textEdited.connect(self._typed)
        self.quick.returnPressed.connect(self.submit_quick)

    # ---- start and stop
    def talk(self):
        """A click on Simba, or the listening shortcut."""
        self.answer_until = 0.0
        if self.settings["mic_muted"]:
            self.say_muted()
        elif self.dictating:
            self.stop_dictation()
        elif self.pending:
            return
        elif self.conversation:
            if self.speaker.speaking or (self.mic_state == "idle" and not self.busy):
                self.speaker.stop()                 # first press: cut him off and listen
                self.mic.toggle("talk")
            else:
                self.end_conversation()             # second press: finish
        else:
            self.send_timer.stop()
            self.empty_wakes = 9                    # a click never re-listens by itself
            self.mic.toggle()

    def _called(self):
        """You said Hey Simba, or talked over him."""
        if self.dictating or self.pending:
            return
        self.empty_wakes, self.answer_until = 0, 0.0
        if self.settings["wake_conversation"] and not self.conversation:
            self.start_conversation()
        self.mic.toggle("talk" if self.conversation else "command")

    # ---- conversation
    def start_conversation(self):
        if self.settings["mic_muted"]:
            self.say_muted()
            return
        if not self.conversation:
            self.conversation, self.idle_since, self.chirp_due = True, time.monotonic(), True
            self.say_caption("Listening. Say stop listening to finish.", 4)
            self.talk_timer.start()

    def end_conversation(self, message="Okay, I've stopped listening."):
        if self.conversation:
            self.conversation = False
            self.talk_timer.stop()
            self.speaker.stop()
            self.mic.cancel()
            self.hide_quick()
            self.announce(message, keep=True)

    def _conversation_tick(self):
        now = time.monotonic()
        if self.busy or self.pending or self.dictating or self.send_timer.isActive():
            self.idle_since = now
            return
        if self.mic_state != "idle" or now < self.speaker.quiet_until:
            return
        rest = self.settings["rest_minutes"]
        if rest and now - self.idle_since > rest * 60:
            self.end_conversation("I'll rest now. Say Hey Simba when you need me.")
            return
        if self.chirp_due and self.settings["chirp"]:
            self.speaker.tone(1200)
        self.chirp_due = False
        self.mic.toggle("talk")
        if self.mic_state != "listening":
            self.end_conversation("Sorry, I can't use the microphone.")

    # ---- what the microphone reports
    def _mic_changed(self, state):
        self.mic_state = state
        self.chat.mic.setText({"listening": "Stop", "working": "…", "idle": "Mic"}[state])
        if state == "listening":
            self.quick.clear()
            self.quick.setPlaceholderText("Say yes or no" if self.pending else self._you_said() or (
                "Say stop listening to finish" if self.conversation else "Listening…  (Esc to cancel)"))
            self.show_quick()
        elif state == "idle":
            self.quick.setPlaceholderText(self._you_said() or "Ask Simba…")
            if not self.send_timer.isActive() and not self.quick.text() and not self._you_said():
                self.quick.hide()

    def _heard(self, text):
        self.note(new=True, heard=text)
        self.last_heard = text
        text = dictation.apply_words(text, self.settings["words"])
        if not commands.clean(text):                     # only his name: keep listening for the rest
            self.hide_quick()
            if self.empty_wakes < 1:
                self.empty_wakes += 1
                QTimer.singleShot(0, lambda: self.mic.toggle("command", resume=True))
            return
        self.heard_text, self.quick_source = text, "voice"
        self.show_quick()
        self.quick.setText(text)
        self.send_timer.start()                          # Esc cancels; typing stops the countdown

    def _result(self, purpose, text):
        """Answers that do not go through the quick box."""
        if purpose == "confirm" and self.pending:
            verdict = answer_of(text)
            if verdict is not None:
                self.resolve(verdict)
        elif purpose == "talk":
            self.quick.clear()
            if text and self.conversation:
                self.note(new=True, heard=text)
                self.last_heard = text
                self.idle_since = time.monotonic()
                self._show_words(text)
                if commands.clean(text):
                    self.handle(text, "voice")
        elif purpose == "stop_windows" and self.dictating:
            self.stop_dictation(by_voice=True)

    # ---- the quick box
    def _you_said(self):
        return f"You said: {self.last_heard}" if time.monotonic() < self.words_until else ""

    def _show_words(self, text):
        """Keep your words on screen for a moment, so you can see what he heard."""
        self.words_until = time.monotonic() + 3.5
        self.quick.clear()
        self.quick.setPlaceholderText(self._you_said())
        self.show_quick()
        QTimer.singleShot(3600, self._hide_if_done)

    def _hide_if_done(self):
        if time.monotonic() >= self.words_until and not self.quick.text() and not self.send_timer.isActive():
            self.quick.setPlaceholderText("Ask Simba…")
            if self.mic_state == "idle":
                self.quick.hide()

    def show_quick(self):
        self.quick.show()
        self.place_quick()

    def hide_quick(self):
        self.quick.clear()
        self.quick.hide()

    def toggle_quick(self):
        if self.quick.isVisible():
            self.hide_quick()
        else:
            self.show_quick()
            self.quick.activateWindow(); self.quick.setFocus()

    def _typed(self, _text):
        self.quick_source = "typed"
        self.send_timer.stop()
        if self.mic_state != "idle":
            self.mic.cancel()

    def cancel_quick(self):
        self.heard_text = None
        self.send_timer.stop()
        self.mic.cancel()
        self.hide_quick()

    def submit_quick(self):
        self.send_timer.stop()
        text = self.quick.text().strip()
        source, self.quick_source = self.quick_source, "typed"
        heard, self.heard_text = self.heard_text, None
        if heard and text and source == "typed":
            self._learn(heard, text)
        if text and self.handle(text, source):
            self.hide_quick()

    def _learn(self, heard, fixed):
        """You corrected a word: remember it."""
        if not self.settings["learn"]:
            return
        words = self.settings["words"]
        known = {said.lower() for said, _written in dictation.word_list(words)}
        new = [(w, r) for w, r in teach.lessons(heard, fixed) if w.lower() not in known]
        if new:
            self.settings["words"] = "\n".join([words.strip()] + [f"{w} = {r}" for w, r in new]).strip()
            self.settings.save()
            self.apply_hotwords()
            self.chat.add("I learned: " + ", ".join(f"{w} means {r}" for w, r in new))
