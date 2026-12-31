"""Small, varied things Simba says, so he does not sound like a machine."""
import random
from datetime import datetime

_LINES = {
    "start": ["On it", "Sure", "Okay", "Right away", "Got it"],
    "thinking": ["Let me see", "One moment", "Let me think"],
    "back": ["Welcome back", "Hello again", "Good to see you"],
    "stopped": ["Okay, everything is stopped", "Stopped"],
    "show": ["Here I am", "I'm back"],
}
_last = {}


def pick(kind):
    """A line of this kind, never the same one twice in a row."""
    choices = [line for line in _LINES[kind] if line != _last.get(kind)]
    _last[kind] = random.choice(choices)
    return _last[kind]


def greeting(now=None):
    hour = (now or datetime.now()).hour
    return "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"


def speakable(text):
    """What to read aloud: leave out web addresses and lists of sources."""
    lines = text.split("\nSources:")[0].splitlines()
    return "\n".join(line for line in lines if not line.strip().startswith("http"))
