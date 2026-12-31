"""Reminders and timers. Saved to a file, so they survive a restart."""
import json, re, threading
from datetime import datetime, timedelta
from pathlib import Path

FILE = Path.home() / ".simba_reminders.json"
LOCK = threading.Lock()
WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
         "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty five": 45,
         "forty-five": 45, "sixty": 60}
NUMBER = r"(\d+(?:\.\d+)?|" + "|".join(sorted(WORDS, key=len, reverse=True)) + ")"
UNIT = r"(second|sec|minute|min|hour|hr|day)s?"

def _load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []

def _save(items):
    FILE.write_text(json.dumps(items, indent=2), encoding="utf-8")

def add(when, text):
    with LOCK:
        _save(sorted(_load() + [{"at": when.isoformat(timespec="seconds"), "text": text}], key=lambda r: r["at"]))
    day = "" if when.date() == datetime.now().date() else when.strftime(" on %A %d %B")
    return f"Okay. I'll remind you at {when:%I:%M %p}{day}: {text}"

def show():
    items = _load()
    if not items:
        return "You have no reminders."
    return "\n".join(f"{datetime.fromisoformat(r['at']):%a %I:%M %p} - {r['text']}" for r in items)

def clear():
    with LOCK:
        count = len(_load())
        _save([])
    return f"Cancelled {count} reminders."

def due():
    """Remove and return the reminders whose time has come."""
    now = datetime.now().isoformat(timespec="seconds")
    with LOCK:
        items = _load()
        ready = [r for r in items if r["at"] <= now]
        if ready:
            _save([r for r in items if r["at"] > now])
    return ready

def _delta(number, unit):
    value = WORDS.get(number.lower()) or float(number)
    seconds = {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit[0].lower()]
    return timedelta(seconds=value * seconds)

def _clock(hour, minute, half, tomorrow):
    hour, minute = int(hour), int(minute or 0)
    if half:
        hour = hour % 12 + (12 if half.lower().startswith("p") else 0)
    if hour > 23 or minute > 59:
        return None
    now = datetime.now()
    when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if tomorrow:
        return when + timedelta(days=1)
    step = timedelta(hours=12 if not half and 0 < hour <= 12 else 24)
    while when <= now:
        when += step
    return when

def parse(said):
    """Return a reply if the sentence is about reminders, else None."""
    try:
        return _parse(said)
    except (OverflowError, ValueError):
        return "That time is too far away, or I did not understand it."

def _parse(said):
    low = said.lower().replace("half an hour", "30 minutes").replace("a.m", "am").replace("p.m", "pm")
    low = low.rstrip(".")
    if low in ("list reminders", "show reminders", "my reminders", "what are my reminders"):
        return show()
    if low in ("cancel reminders", "cancel all reminders", "clear reminders", "cancel timer", "cancel timers"):
        return clear()
    m = re.fullmatch(rf"(?:set |start )?(?:a )?timer (?:for )?{NUMBER} {UNIT}", low) or \
        re.fullmatch(rf"(?:set |start )?(?:a )?{NUMBER}[ -]{UNIT} timer", low)
    if m:
        return add(datetime.now() + _delta(m[1], m[2]), "your timer is up")
    m = re.fullmatch(rf"remind me in {NUMBER} {UNIT}(?: (?:to |that |about )?(.+))?", low) or None
    if m:
        return add(datetime.now() + _delta(m[1], m[2]), m[3] or "time's up")
    m = re.fullmatch(rf"remind me (?:to |about )?(.+?) in {NUMBER} {UNIT}", low)
    if m:
        return add(datetime.now() + _delta(m[2], m[3]), m[1])
    clock = r"(\d{1,2})(?:[:.](\d\d))? ?(am|pm)?"
    m = re.fullmatch(rf"remind me (tomorrow )?at {clock}( tomorrow)? (?:to |that |about )?(.+)", low)
    if m:
        when = _clock(m[2], m[3], m[4], m[1] or m[5])
        return add(when, m[6]) if when else "That isn't a time I understand."
    m = re.fullmatch(rf"remind me (?:to |about )?(.+?) (tomorrow )?at {clock}( tomorrow)?", low)
    if m:
        when = _clock(m[3], m[4], m[5], m[2] or m[6])
        return add(when, m[1]) if when else "That isn't a time I understand."
    if low.startswith("remind me"):
        return "Say it like: remind me in 20 minutes to call Sam, or remind me at 3 pm to send the report."
    return None
