"""Your keyboard shortcuts, and Esc to cancel."""
import time
from simba.windows import hotkeys, keys


class Shortcuts:
    def apply_shortcuts(self):
        s = self.settings
        for name in ("hold", "free", "listen", "talk", "stop", "hide", "mute"):
            try:
                self.keyboard.set_combos(name, hotkeys.listed(s[name + "_key"]))
            except ValueError as error:
                self.keyboard.set_combos(name, [])
                self.notice(f"Shortcut not set: {error}")

    def _watch_keys(self):
        """Your shortcuts, and Esc to cancel."""
        esc, was = keys.held(0x1B), self.esc_down
        self.esc_down = esc
        if esc and not was:
            self._escape()
        if self.capturing:                                  # you are choosing a shortcut in Settings
            return
        for event in self.gesture.update(self.keyboard.pressed("hold"), time.monotonic()):
            if event == "hold_start":
                self.start_dictation("type", hold=True)
            elif event == "hold_end" and self.dictating and self.session.hold:
                self.stop_dictation()
            elif event == "hands_free":
                self._toggle_dictation()
            elif event == "stop":
                self.stop_dictation()
        for name, action in (("mute", self.toggle_mute), ("free", self._toggle_dictation), ("listen", self._listen_key), ("talk", self._toggle_conversation),
                             ("stop", self.stop_everything),
                             ("hide", self.toggle_hidden)):
            down = self.keyboard.pressed(name)
            if down and not self.keys_down.get(name):
                action()
            self.keys_down[name] = down

    def _listen_key(self):
        """Once: listen for one command. Twice quickly: keep listening."""
        now = time.monotonic()
        twice, self.listen_tap = now - self.listen_tap < .5, now
        if twice and not self.conversation and not self.pending and not self.dictating:
            self.listen_tap = -9.0
            self.mic.cancel()
            self.start_conversation()
            return
        if self.conversation:
            self.listen_tap = -9.0                          # stopping, so a second press must not start again
        self.talk()

    def _toggle_conversation(self):
        self.end_conversation() if self.conversation else self.start_conversation()

    def _toggle_dictation(self):
        self.stop_dictation() if self.dictating else self.start_dictation("type", free=True)

    def _escape(self):
        if self.pending:
            self.resolve(False)
        elif self.dictating:
            self.stop_dictation(discard=True)
        elif self.conversation:
            self.end_conversation()
        elif self.send_timer.isActive() or self.mic_state == "listening":
            self.cancel_quick()
        elif self.speaker.speaking:
            self.speaker.stop()
