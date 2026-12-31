"""What the lion shows: moods, captions, hiding, and muting the microphone."""
import time
from PySide6.QtCore import QPoint
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QSystemTrayIcon
from simba.core import replies
from simba.windows import keys


class MascotControl:
    # ---------------------------------------------------------------- every moment
    def current_mood(self):
        if self.dictating:
            return "recording"
        if self.pending:
            return "asking"
        if self.mic_state != "idle":
            return "listening" if self.mic_state == "listening" else "thinking"
        if self.busy:
            return "working"
        return "speaking" if self.speaker.speaking else "idle"

    def _caption(self, now):
        dots = "." * (int(now * 3) % 4)
        if self.dictating:
            seconds = int(now - self.session.began)
            return f"● {'Notes' if self.session.mode == 'notes' else 'Dictating'} {seconds // 60}:{seconds % 60:02d}"
        if self.pending:
            return "Say yes or no" if self.pending.by_voice else "Please click yes or no"
        if now < self.answer_until and self.mic_state != "working" and not self.busy:
            return self.answer                               # the blue glow still shows he is listening
        if self.mic_state == "listening":
            return "Listening" + dots
        if self.mic_state == "working":
            return "Working out what you said" + dots
        if now < self.caption_until:
            return self.caption
        return "Working" + dots if self.busy else ""

    def _tick(self):
        keys.remember_window()
        now = time.monotonic()
        self.mascot.mood, self.mascot.caption = self.current_mood(), self._caption(now)
        if self.mascot.mood != "idle":
            self.last_active = now
        calm = self.settings["light"] and self.mascot.mood == "idle" and now > max(self.mascot.flash_until, self.mascot.lively_until) \
            and not self.mascot.hold
        self.timers["_tick"].setInterval(120 if calm else 40)
        self.tray.set_mood("muted" if self.settings["mic_muted"] and self.mascot.mood == "idle" else self.mascot.mood)
        self.mascot.tick()
        if self.quick.isVisible():
            self.place_quick()

    def place_quick(self):
        box, lion = self.quick, self.mascot
        screen = (lion.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        if lion.isVisible():
            at = QPoint(lion.x() + (lion.width() - box.width()) // 2, lion.y() + (lion.bubble_top if lion.caption else 80) - box.height() - 4)
        else:
            at = QPoint(screen.right() - box.width() - 16, screen.bottom() - box.height() - 16)
        box.move(max(screen.left(), min(at.x(), screen.right() - box.width())), max(screen.top(), at.y()))

    # ---------------------------------------------------------------- hide, minimise, menus and windows
    def hide_mascot(self, quiet=False):
        self.hidden = True
        self.mascot.hide()
        self.taskbar.hide()
        if not quiet and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.showMessage("Simba is hidden", "I'm still listening. Click the lion beside the clock, "
                                  "or say Simba, come back.", self.tray.icons["idle"], 4000)

    def show_mascot(self, quiet=False):
        self.hidden = self.auto_hidden = False
        self.taskbar.hide()
        self.mascot.show()
        self.mascot.wave()
        if not quiet:
            self.announce(replies.pick("show"), keep=True)

    def minimize_mascot(self):
        self.hidden = True
        self.mascot.hide()
        self.taskbar.show_button()

    def toggle_hidden(self):
        self.show_mascot(quiet=True) if self.hidden else self.hide_mascot()

    # ---- the microphone switch
    def toggle_mute(self):
        self.set_mic_muted(not self.settings["mic_muted"])

    def set_mic_muted(self, muted):
        self.settings["mic_muted"] = muted
        self.settings.save()
        if muted:
            if self.conversation:
                self.conversation = False
                self.talk_timer.stop()
            self.stop_dictation(discard=True)
            if self.pending:
                self.pending.by_voice = False           # answer by clicking
            self.cancel_quick()
        self.mic.set_muted(muted)
        self.mascot.muted = muted
        self.announce("Microphone muted. Right-click me to turn it on again." if muted else "Microphone on.", keep=True)

    def say_muted(self):
        self.show_answer("Your microphone is muted. Right-click me to turn it on.")
