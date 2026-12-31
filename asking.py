"""Yes and no questions, answered by voice, keyboard or mouse."""
import re
import threading
import time
from dataclasses import dataclass, field
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QMessageBox

CLICK_ONLY = ("run PowerShell", "install_app", "uninstall_app", "read_text_file")     # details worth reading
WHY = {"delete_to_recycle_bin": "it deletes something", "install_app": "it installs something",
       "uninstall_app": "it removes an app", "run PowerShell": "it runs a command",
       "read_text_file": "the text may go to a cloud brain", "sleep_pc": "it stops what you are doing",
       "restart_pc": "it stops what you are doing", "shut_down_pc": "it stops what you are doing",
       "close_app": "it closes everything"}

PLAIN = {"delete_to_recycle_bin": "move to the Recycle Bin:", "install_app": "install", "uninstall_app": "uninstall",
         "sleep_pc": "put the PC to sleep", "restart_pc": "restart the PC", "shut_down_pc": "shut down the PC",
         "close_app": "close", "press_keys": "press", "click_button": "click", "type_text": "type",
         "read_text_file": "read"}


def answer_of(text):
    """True for yes, False for no, None if unclear."""
    words = re.findall(r"[a-z']+", text.lower())
    if not words:
        return None
    if {"no", "not", "don't", "dont", "cancel", "stop", "nope", "never"} & set(words):
        return False
    yes = words[0] in ("yes", "yeah", "yep", "sure", "confirm", "confirmed", "okay", "ok")
    return True if len(words) <= 5 and (yes or " ".join(words) in ("do it", "go ahead", "please do")) else None


@dataclass
class Question:
    text: str
    details: str = ""
    by_voice: bool = True
    then: object = None                    # called if the answer is yes
    done: threading.Event = field(default_factory=threading.Event)
    yes: bool = False
    box: object = None
    tries: int = 0
    until: float = 0.0


class Asking:
    """Needs: speaker, mic, mic_state, chat, settings, note()."""

    def start_asking(self):
        self.pending = None
        self.ask_timer = QTimer(self, interval=150)
        self.ask_timer.timeout.connect(self._listen_for_answer)

    def confirm(self, name, args):
        """Called from a worker thread. Waits for the answer."""
        what = PLAIN.get(name, name.replace("_", " "))
        about = " ".join(str(v) for v in args.values())[:60]
        why = WHY.get(name, "it may send, enter or change something you did not mention")
        question = Question(f"Are you sure you want to {what} {about}?".replace(" ?", "?"),
                            "\n".join(f"{k}: {v}" for k, v in args.items()) + f"\n\nI'm asking because {why}.",
                            by_voice=name not in CLICK_ONLY)
        self.bridge.asked.emit(question)
        self.note(asked=f"asked because {why}")
        question.done.wait(90)
        question.done.set()
        return question.yes

    def ask_user(self, text, then):
        self.show_question(Question(text, then=then))

    def show_question(self, question):
        if question.done.is_set():
            return
        if self.pending:                                       # one at a time; the second counts as no
            question.done.set()
            return
        self.pending = question
        question.until = time.monotonic() + 60
        box = question.box = QMessageBox(QMessageBox.Question, "Simba asks", question.text,
                                         QMessageBox.Yes | QMessageBox.No)
        box.setTextFormat(Qt.PlainText)
        box.setInformativeText(question.details.strip())
        box.setDefaultButton(QMessageBox.No)
        box.setWindowFlag(Qt.WindowStaysOnTopHint)
        box.setAttribute(Qt.WA_ShowWithoutActivating)
        box.finished.connect(lambda _code, b=box: self._clicked(b))
        box.show()
        self.chat.add(question.text)
        if self.settings["voice"]:
            self.speaker.say(question.text + (" Say yes or no." if question.by_voice else " Please check the box and click."))
        self.ask_timer.start()

    def _listen_for_answer(self):
        question, now = self.pending, time.monotonic()
        if not question:
            self.ask_timer.stop()
        elif now > question.until:
            self.resolve(False)
        elif question.by_voice and self.mic_state == "idle" and now > self.speaker.quiet_until and question.tries < 3:
            question.tries += 1
            self.mic.toggle("confirm")

    def _clicked(self, box):
        if self.pending and self.pending.box is box:
            self.resolve(box.clickedButton() is box.button(QMessageBox.Yes))

    def resolve(self, yes):
        question, self.pending = self.pending, None
        if not question:
            return
        self.ask_timer.stop()
        self.speaker.stop()
        self.mic.cancel()
        self.hide_quick()
        question.box.close()
        question.box.deleteLater()
        question.yes = yes
        question.done.set()
        if yes and question.then:
            QTimer.singleShot(0, question.then)
