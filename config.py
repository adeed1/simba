"""Where things live, default settings, and loading and saving your settings."""
import json
import os
from pathlib import Path
from simba.windows import secrets

ROOT = Path(__file__).resolve().parent.parent
ASSETS, MODELS, CONFIG, VOICES = ROOT / "assets", ROOT / "models", ROOT / "config", ROOT / "voices"
FILE = Path.home() / ".simba_mascot.json"
APP_VERSION = "1.3"

DEFAULTS = {
    # general
    "call_me": "", "text_size": 14, "floating": True, "scale": 0.85, "start_hidden": False,
    "hide_fullscreen": True, "acknowledge": True, "welcome": True, "morning": False, "control_ask": "smart", "light": False, "glow": 100, "theme": "system",
    # voice
    "voice": True, "voice_engine": "piper", "voice_name": "en_US-ryan-medium", "voice_options": {}, "voice_services": [],
    "pitch": 1.15, "voice_speed": 1.0, "voice_volume": 1.0, "speaker": "",
    # listening
    "mic": "", "mic_muted": False, "mic_auto": True, "mic_volume": 1.0, "command_engine": "local", "whisper_model": "base.en", "live": True, "detector": "silero",
    "detector_sensitivity": 0.5, "end_pause": 1.5,
    # wake word
    "wake_on": True, "wake_engine": "simba", "wake_phrases": ["hey simba"], "wake_sensitivity": 0.5,
    # conversation
    "wake_conversation": False, "rest_minutes": 2, "chirp": True, "interrupt": True, "audio_out": "speakers",
    "interrupt_seconds": 0.5, "own_voice_check": True, "echo_delay": 0.0,
    # shortcuts
    "hold_key": ["rctrl+b"], "free_key": [], "listen_key": ["rctrl+space"], "talk_key": [],
    "stop_key": ["rctrl+backspace"], "hide_key": ["rctrl+h"], "mute_key": [],
    # dictation, learning, Telegram
    "dictation_engine": "windows", "words": "", "learn": True, "tg_on": False, "tg_token": "", "tg_user": "",
    # brains
    "brains": [], "active": "", "fallback": False,
}
VERSION = 3
SHORTCUTS = ("hold_key", "free_key", "listen_key", "talk_key", "stop_key", "hide_key", "mute_key")


class Settings(dict):
    """Your settings, with defaults for anything you have not changed."""

    def __missing__(self, key):
        value = DEFAULTS[key]
        if isinstance(value, (list, dict)):      # never hand out the shared default itself
            value = self[key] = type(value)(value)
        return value

    def get(self, key, default=None):
        return self[key] if key in self or key in DEFAULTS else default

    def save(self):
        """Write to a temporary file first, so a crash cannot leave half a file."""
        temporary = FILE.with_suffix(".tmp")
        temporary.write_text(json.dumps(secrets.each(self, secrets.lock), indent=2), encoding="utf-8")
        os.replace(temporary, FILE)


def _lost_a_key(before, after):
    """True if something locked came out empty."""
    found = []
    secrets.each(before, lambda v: found.append(v) or v)
    opened = []
    secrets.each(after, lambda v: opened.append(v) or v)
    return any(str(a).startswith(secrets.MARK) and not b for a, b in zip(found, opened))


def load():
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError
    except (OSError, ValueError):
        data = {}
    try:
        plain = secrets.each(data, secrets.unlock)
    except (AttributeError, TypeError, KeyError):           # a damaged list: keep what we can
        plain = data
    if _lost_a_key(data, plain):                            # keep the locked keys in case Windows can read them later
        try:
            FILE.with_suffix(".locked-keys.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError:
            pass
    settings = Settings(plain)
    before = settings.get("version", 1) if data else VERSION
    if before < 2:
        # Move to the new wake word model; a very high slider was only needed by the old one.
        if settings["wake_engine"] == "sherpa":
            settings["wake_engine"] = "simba"
            settings["wake_sensitivity"] = 0.5
    if before < 3:
        for name in SHORTCUTS:                   # one shortcut became a list
            if isinstance(data.get(name), str):
                settings[name] = [data[name]] if data[name] else []
        if data.get("hold_to_talk") is False:
            settings["hold_key"] = []
        if data.get("pos"):                      # his window grew to fit longer answers; keep his feet in place
            settings["pos"] = [data["pos"][0] - 28, data["pos"][1] - 44]
    settings["version"] = VERSION
    return settings
