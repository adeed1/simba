"""Commands that work without a brain.

parse() turns a sentence into a Step (or a plain reply, or None if it is not a command).
run() carries it out.
"""
import difflib
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from simba import tools
from simba.config import CONFIG
from simba.core import agent, news, reminders, teach, undo
from simba.tools import system
from simba.windows import keys

CUSTOM, ROUTINES = CONFIG / "commands.json", CONFIG / "routines.json"
FOLDERS = {name.lower(): name for name in ("Documents", "Downloads", "Desktop", "Pictures", "Music", "Videos")}
FIXED = {
    "time_now": ("time", "what time is it", "what's the time", "what is the time", "date", "what's the date",
                 "what day is it"),
    "disk_space": ("disk space", "check disk space"), "pc_info": ("pc info",), "lock_pc": ("lock",),
    "sleep_pc": ("sleep",), "restart_pc": ("restart",), "shut_down_pc": ("shut down", "shutdown"),
    "cancel_shutdown": ("cancel shutdown", "cancel shut down"),
    "screenshot": ("screenshot", "take a screenshot", "take screenshot"),
    "wifi_status": ("wifi status", "wi-fi status"), "ip_address": ("ip address", "what's my ip address"),
    "open_settings": ("open settings",),
}
PHRASES = {phrase: name for name, phrases in FIXED.items() for phrase in phrases}
SIMBA = {                                        # things Simba does with himself
    ("dictation", "notes"): ("start taking notes", "start notes", "take notes", "start note taking"),
    ("dictation", "stop"): ("stop dictation", "stop dictating", "stop notes", "stop taking notes"),
    ("conversation", "start"): ("keep listening", "let's talk", "lets talk", "start conversation", "talk with me"),
    ("conversation", "stop"): ("stop listening", "stop conversation", "goodbye", "bye", "that's all", "go to rest"),
    ("mascot", "hide"): ("hide", "hide yourself", "go away", "go to the tray", "go hide", "disappear", "get out of the way"),
    ("mascot", "show"): ("come back", "show yourself", "show up", "unhide", "where are you", "come here", "come out", "appear"),
    ("mascot", "minimize"): ("minimize", "minimise", "minimize yourself", "minimise yourself"),
    ("everything", "stop"): ("stop", "stop everything", "stop it", "be quiet", "quiet", "shut up"),
    ("mic", "mute"): ("mute the mic", "mute mic", "mute the microphone", "mute microphone", "mute your mic", "mute your microphone",
                      "mute yourself", "turn off the mic", "turn off the microphone", "stop the mic"),
    ("mic", "unmute"): ("unmute the mic", "unmute mic", "unmute the microphone", "unmute microphone", "turn on the mic",
                        "turn on the microphone"),
    ("again", ""): ("say that again", "say it again", "repeat", "repeat that", "repeat it", "what did you say", "pardon"),
    ("pace", "slower"): ("speak slower", "talk slower", "slow down", "speak more slowly", "talk more slowly", "say that slower",
                         "say it slower", "speak slowly"),
    ("pace", "faster"): ("speak faster", "talk faster", "speed up", "speak more quickly", "say that faster", "say it faster"),
    ("pace", "normal"): ("normal speed", "speak normally", "talk normally", "speak at normal speed"),
    ("loudness", "louder"): ("speak louder", "talk louder", "speak up", "your voice louder"),
    ("loudness", "quieter"): ("speak quieter", "talk quieter", "speak softly", "speak more quietly", "your voice quieter"),
    ("undo", ""): ("undo", "undo that", "undo it", "take that back"),
}
SELF = {phrase: key for key, phrases in SIMBA.items() for phrase in phrases}
OWN = ("mic", "dictation", "mascot", "conversation", "everything", "again", "pace", "loudness", "correct")    # done by the assistant
PC_ONLY = ("type_text", "press_keys", "mouse", "click_button", "powershell", "undo", "close_app") + OWN
VERBS = re.compile(r"(?:please |just |also |go |go and |to )*(?:open|close|type|press|hit|click|double click|right click|"
                   r"search|scroll|make|create|start|launch|lock|mute|take|volume|play|find|minimi[sz]e|move|select)\b", re.I)
DEVICE = r"(?:the |my |this )?(?:computer|pc|laptop)"
HELP = """Things I can do without a brain:
Apps: open NAME, close NAME, close everything, open YouTube and search for NAME
Keyboard: type TEXT, press Ctrl S, click NAME, scroll down
Files: make folder NAME, find file NAME, list downloads, delete NAME, undo
PC: volume up, mute, brightness 60, screenshot, lock, sleep, restart, shut down, disk space, wifi status
Daily: remind me in 10 minutes to NAME, set a timer for 5 minutes, list reminders, latest news, research TOPIC
Me: mute the mic, start dictation, start taking notes, keep listening, stop listening, remember that NAME, hide, come back, stop
My voice: say that again, speak slower, speak faster, normal speed, speak louder, speak quieter
If I misheard: I meant NAME
Join steps with "and": open Notepad and type hello and press enter."""


@dataclass
class Step:
    """One thing to do. `steps` is used when a sentence holds several."""
    name: str
    args: dict = field(default_factory=dict)
    steps: list = field(default_factory=list)


# ---------------------------------------------------------------- your own files
def _read(path):
    try:
        return {k.lower(): v for k, v in json.loads(path.read_text(encoding="utf-8")).items()}
    except FileNotFoundError:
        return {}
    except (ValueError, AttributeError):
        raise ValueError(f"{path.name} has a typing mistake, so I can't use it.") from None


# ---------------------------------------------------------------- understanding
def clean(text):
    """Remove the name, politeness and full stops around a command."""
    said = re.sub(r"^\W*(?:(?:hey|hi|ok|okay)\W+)?(?:s[iy]mb(?:a|er|ah|re)\b\W*)?", "", text.strip(), flags=re.I) or ""
    said = re.sub(r"^(?:(?:please|can you|could you|would you|just|now|simply|go ahead and|and)\s+)+", "", said, flags=re.I)
    said = re.sub(r",?\s+please\W*$", "", said, flags=re.I)
    return re.sub(r"[.!?\s]+$", "", said)


def parse(text, typed=False):
    """A Step, a plain reply (str), or None."""
    if typed and re.match(r"\s*ps:", text, flags=re.I):              # typed only, never spoken
        command = text.split(":", 1)[1].strip()
        return Step("powershell", {"command": command}) if command else "Type a command after ps:"
    said = clean(text)
    if not said:
        return None
    said = re.sub(r"^(?:(?:go to|open|in) )?(?:the )?start(?: menu)?,?(?: and)?(?: then)? (?=(?:open|launch|start) )", "",
                  said, flags=re.I)
    exact = re.fullmatch(r"type (?:the words?|exactly) (.+)", said, flags=re.I)
    if exact:
        return Step("type_text", {"text": exact[1]})
    several = _several(said)
    return several if several else _single(said)


def _several(said):
    """Split "open Notepad and type hello and press enter" into steps, but keep "fish and chips" whole."""
    if re.match(r"(?:remember|remind|research|help|what|who|how|why|when|write|tell|explain|look up)\b", said, flags=re.I):
        return None
    pieces = re.split(r"(,? and then |,? then |, and |, | and )", said, flags=re.I)
    parts = [pieces[0]]
    for joiner, piece in zip(pieces[1::2], pieces[2::2]):
        if VERBS.match(piece) and _single(clean(piece), alone=False) is not None:
            parts.append(piece)
        else:
            parts[-1] += joiner + piece
    if len(parts) < 2:
        return None
    steps, browser, site = [], "", ""
    for part in parts:
        step = _single(clean(part), alone=False)
        if not isinstance(step, Step) or step.name in ("steps", "conversation", "everything", "correct", "again"):
            return None
        if step.name == "open_app" and step.args["name"].lower() in ("chrome", "google chrome", "edge", "firefox"):
            browser = step.args["name"].lower()
        elif step.name == "open_site":
            site = step.args["site"]
            step.args["browser"] = browser
            if browser and steps and steps[-1].name == "open_app":
                steps.pop()                                          # the site opens the browser anyway
        elif step.name == "type_text" and site and steps[-1].name == "open_site":
            step = Step("open_site", {"site": site, "search": step.args["text"], "browser": browser})
        elif step.name == "search_here":
            step = Step("open_site", {"site": site or "google", "search": step.args["text"], "browser": browser})
        elif step.name == "press_keys" and steps and steps[-1].args.get("search") and \
                step.args["combination"].lower() == "enter":
            continue                                                 # the search has already been sent
        if step.args.get("search") and steps and steps[-1].name == "open_site" and not steps[-1].args.get("search"):
            steps.pop()                                              # go straight to the results
        steps.append(step)
    if any(s.name == "dictation" for s in steps[:-1]):
        return None
    return Step("steps", steps=steps) if len(steps) > 1 else steps[0]


def _single(said, alone=True):
    said = re.sub(r"^(?:launch|start up|run) ", "open ", said, flags=re.I)
    said = re.sub(r"^(?:open|go to|show) (?:the )?start(?: menu)?$", "press windows", said, flags=re.I)
    low = said.lower()
    for pattern, word in ((rf"put {DEVICE} to sleep|sleep {DEVICE}|go to sleep", "sleep"),
                          (rf"(?:restart|reboot) {DEVICE}", "restart"),
                          (rf"(?:shut down|shutdown|turn off|switch off) {DEVICE}", "shut down"),
                          (rf"lock {DEVICE}", "lock")):
        if re.fullmatch(pattern, low):
            low = word
    if alone:
        if low in ("help", "commands", "what can you do"):
            return HELP
        for path in (CUSTOM, ROUTINES):
            try:
                mine = _read(path)
            except ValueError as error:
                if low in ("routines", "my commands"):
                    return str(error)
                continue
            if low in mine:
                return Step("custom", {"spec": mine[low]}) if path == CUSTOM else _routine(mine[low])
            if path == ROUTINES and low == "routines":
                return "Your routines: " + (", ".join(mine) or "none yet")
        for answer in (reminders.parse(said), teach.parse(said)):
            if answer is not None:
                return answer
    for wording in (low, _loose(low)):
        if wording in SELF:
            name, mode = SELF[wording]
            return Step(name, {"mode": mode})
    if low not in PHRASES and _loose(low) in PHRASES:
        low = _loose(low)
    if low in PHRASES:
        return Step(PHRASES[low])
    if low in ("mute", "unmute", "volume up", "volume down", "turn the volume up", "turn the volume down",
               "turn it up", "turn it down", "louder", "quieter"):
        action = "mute" if "mute" in low else "up" if low.endswith("up") or low == "louder" else "down"
        return Step("volume", {"action": action})
    if low == "dictation" or re.fullmatch(r"(?:start|begin|resume)(?: the| my)? (?:dictat\w*|typing)"
                                          r"(?: again| now| mode| for me| here)?", low):
        return Step("dictation", {"mode": "type"})
    if low in ("click", "right click", "double click", "scroll up", "scroll down", "move left", "move right",
               "move up", "move down"):
        return Step("mouse", {"action": low})
    return _news(low) or _patterns(said, alone) or (_near(low) if alone else None)


def _loose(low):
    """The same command without the words people put around it: "you go hide for me" -> "go hide"."""
    low = re.sub(r"^(?:(?:you|i want you to|i need you to|i'd like you to|let's|now|then|so|okay|and|kindly) )+", "", low)
    low = re.sub(r" (?:a little bit|a bit|a little|just) (?=\w)", " ", low)
    low = re.sub(r"(?: (?:now|for me|for a while|for now|again|a bit|a little|a little bit|then|simba|thanks|thank you))+$", "", low)
    return low


def _routine(spec):
    steps = [parse(text) for text in spec if isinstance(text, str)]
    return Step("steps", steps=[s if s is not None else f"I don't know the step: {t}" for s, t in zip(steps, spec)])


def _news(low):
    m = re.fullmatch(r"(?:(?:go and |go )?(?:find|get|read|give|tell|show|bring)(?: me)?(?: back)? )?(?:the )?"
                     r"(?:(?:latest|today's|top) )?(?:(australian?|world|global) )?(?:news|headlines)"
                     r"(?: (?:for|from|of|in) (?:the )?(world|australia))?", low)
    if not m:
        return None
    place = m[1] or m[2] or ""
    return Step("news", {"region": "australia" if place.startswith("australia") else "world" if place else "both"})


SITE = "|".join(sorted(map(re.escape, ("youtube", "google", "gmail", "facebook", "netflix", "github", "google maps",
                                       "whatsapp web", "amazon", "linkedin", "wikipedia")), key=len, reverse=True))
PATTERNS = [
    (r"(?:no,? |sorry,? )*(?:i (?:meant|mean|said)|i was saying)(?: to say)?,? (.+)", lambda m: Step("correct", {"text": m[1]})),
    (rf"(?:open|go to) ({SITE})(?: website| dot com|\.com)?", lambda m: Step("open_site", {"site": m[1].lower()})),
    (rf"search (?:on )?({SITE}) for (.+)", lambda m: Step("open_site", {"site": m[1].lower(), "search": m[2]})),
    (rf"(?:search (?:for )?|find |play )(.+?) on ({SITE})", lambda m: Step("open_site", {"site": m[2].lower(), "search": m[1]})),
    (r"(?:research|search (?:the )?(?:web|internet) (?:for|about)|look up|news (?:about|on)) (.+)",
     lambda m: Step("research", {"question": m[1]})),
    (r"search (?:for )?(?:the )?app (.+)", lambda m: Step("search_app_store", {"name": m[1]})),
    (r"type (.+)", lambda m: Step("type_text", {"text": m[1]})),
    (r"(?:press|hit) (.+?)(?: key| button)?", lambda m: Step("press_keys", {"combination": m[1]})),
    (r"click (?:on )?(?:the )?(.+?)(?: button| link| tab| key)?", lambda m: _click(m[1])),
    (r"(?:set )?(?:the )?brightness(?: to)? (\d{1,3})(?: ?%| percent)?", lambda m: Step("brightness", {"percent": m[1]})),
    (rf"(?:list|show)(?: me)?(?: my)? ({'|'.join(FOLDERS)})", lambda m: Step("list_folder", {"folder": FOLDERS[m[1].lower()]})),
    (rf"open (?:my |the )?({'|'.join(FOLDERS)})(?: folder)?", lambda m: Step("open_path", {"path": FOLDERS[m[1].lower()]})),
    (r"open (?:the )?(.+)", lambda m: Step("open_app", {"name": m[1]})),
    (r"close (?:the )?(.+)", lambda m: Step("close_app", {"name": m[1]})),
    (r"(?:make|create)(?: a)?(?: new)? folder(?: called| named)? (.+)", lambda m: Step("make_folder", {"path": _place(m[1])})),
    (r"(?:find|search for)(?: the| a)? files?(?: called| named)? (.+)", lambda m: Step("find_files", {"name": m[1], "folder": "."})),
    (r"delete (?:the )?(?:folder |file )?(.+)", lambda m: Step("delete_to_recycle_bin", {"path": _place(m[1])})),
    (r"(un)?install (.+)", lambda m: _install(m[2], bool(m[1]))),
]


def _patterns(said, alone):
    for pattern, build in PATTERNS:
        m = re.fullmatch(pattern, said, flags=re.I)
        if m:
            return build(m)
    if not alone:
        m = re.fullmatch(r"search (?:for )?(.+)", said, flags=re.I)
        if m:
            return Step("search_here", {"text": m[1]})
    return None


def _click(name):
    return Step("press_keys", {"combination": name}) if keys.names_keys(name) else Step("click_button", {"name": name})


def _place(name):
    return name if re.search(r"[\\/]", name) else "Documents/" + name     # a bare name means "in Documents"


def _install(name, remove):
    if "." not in name:
        return Step("search_app_store", {"name": name})                   # find the exact ID first
    return Step("uninstall_app" if remove else "install_app", {"app_id": name})


def _near(low):
    """Close enough, for harmless commands only."""
    safe = [p for p, n in PHRASES.items() if n not in ("lock_pc", "sleep_pc", "restart_pc", "shut_down_pc")]
    near = difflib.get_close_matches(low, safe, n=1, cutoff=.87)
    return Step(PHRASES[near[0]]) if near else None


# ---------------------------------------------------------------- doing
def run(step, confirm, remote=False, cfg=None, cancelled=lambda: False):
    """Carry out a step. Returns the reply, or None to let the brain try."""
    if isinstance(step, str):
        return step
    if remote and step.name in PC_ONLY:
        return "That one works only at the PC."
    if step.name == "steps":
        return _run_steps(step.steps, confirm, remote, cfg, cancelled)
    if step.name == "news":
        return news.headlines(step.args["region"])
    if step.name == "research":
        return news.research(step.args["question"], cfg or {})            # Simba explains any problem
    if step.name == "undo":
        return undo.last()
    try:
        if step.name == "custom":
            return _run_custom(step.args["spec"])
        if step.name == "powershell":
            if not confirm("run PowerShell", step.args):
                return "Okay, I won't."
            agent.log(f"POWERSHELL {step.args['command']}")
            return system.powershell(step.args["command"])[:3000] or "Done, with no output."
        out = agent.run_tool(tools.load(), step.name, json.dumps(step.args), confirm, direct=True)
    except Exception as error:
        return f"That didn't work: {error}"
    if out == "The user said no. Do not try again.":
        return "Okay, I won't."
    return None if out == "I can't find that app." else out


def _run_steps(steps, confirm, remote, cfg, cancelled):
    done = []
    for i, step in enumerate(steps):
        if cancelled():
            return "Stopped."
        if isinstance(step, Step) and step.name in OWN:
            continue                                                      # the assistant does this one itself
        out = run(step, confirm, remote, cfg, cancelled)
        failed = out is None or str(out).startswith(("It failed", "That didn't work"))
        name = step.args.get("name", "that") if isinstance(step, Step) else ""
        done.append(out if out is not None else f"I can't find {name}.")
        if failed and i + 1 < len(steps):
            done.append("So I stopped there.")                            # don't type into the wrong place
            break
        if isinstance(step, Step) and step.name in ("open_app", "open_site") and i + 1 < len(steps):
            _pause(2.0 if step.name == "open_app" else 3.0, cancelled)    # let it open first
    return "\n".join(done)


def _pause(seconds, cancelled):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not cancelled():
        time.sleep(.05)


def _run_custom(spec):
    """Your own phrases: {"open": "..."} or {"run": ["program", "argument"]}."""
    if "open" in spec:
        os.startfile(os.path.expandvars(spec["open"]))
    elif "run" in spec:
        subprocess.Popen([os.path.expandvars(part) for part in spec["run"]])
    else:
        return "That command needs an open or run entry."
    return "Done."
