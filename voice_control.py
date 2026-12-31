"""His voice: repeating, speed and loudness, and putting right what was misheard."""
import time
from simba.core.replies import speakable
from simba.core import commands, teach


class VoiceControl:
    # ---------------------------------------------------------------- his voice, and mistakes in hearing
    def _say_again(self):
        if not self.last_said:
            self.announce("I haven't said anything yet.")
            return
        self.show_answer(self.last_said)
        self.speaker.say(speakable(self.last_said))         # even if replies are muted: you asked for it
        self.chirp_due, self.idle_since = self.conversation, time.monotonic()

    def _change_voice(self, what, mode):
        s = self.settings
        if what == "pace":
            s["voice_speed"] = 1.0 if mode == "normal" else round(min(1.6, max(.6, s["voice_speed"] + (.15 if mode == "faster" else -.15))), 2)
            answer = {"normal": "Okay, normal speed.", "faster": "Okay, a bit faster.", "slower": "Okay, a bit slower."}[mode]
        else:
            s["voice_volume"] = round(min(1.5, max(.1, s["voice_volume"] + (.2 if mode == "louder" else -.2))), 2)
            answer = "Okay, louder." if mode == "louder" else "Okay, quieter."
        s.save()
        self.apply_voice()
        self.announce(answer)
        self.chirp_due, self.idle_since = self.conversation, time.monotonic()

    def _correct(self, right):
        """You said "I meant ...": do it again with the right word, and remember it."""
        before = self.last_request
        few = len(right.split()) <= 3 and not commands.VERBS.match(right)      # a word or a name, not a new command
        fixed = teach.meant(before, right) if before and few else None
        whole = fixed is None and (not few or commands.parse(right) is not None)
        if whole:
            fixed = right
        if not fixed:
            self._finish(f"I'm not sure which word to change. Say the whole thing again with {right}.", ok=False)
            return
        if not whole:
            self._learn(before, fixed)
        self.say_caption(f"Okay: {fixed}", 3)
        self.quick.hide()
        self.handle(fixed, "voice")

    def apply_voice(self):
        s, speaker = self.settings, self.speaker
        service = next((x for x in s["voice_services"] if "other:" + x["name"] == s["voice_engine"]), None)
        self.set_voice(s["voice_engine"], s["voice_name"], dict(service or s["voice_options"].get(s["voice_engine"], {})),
                       s["voice_speed"], s["pitch"], s["voice_volume"])
        speaker.device_name, speaker.echo_delay = s["speaker"], s["echo_delay"]

    def set_voice(self, engine, name, options, speed, pitch, volume):
        speaker = self.speaker
        speaker.engine, speaker.name, speaker.options = engine, name, options
        speaker.speed, speaker.pitch, speaker.volume = speed, pitch, volume
