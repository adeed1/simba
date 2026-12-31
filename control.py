"""Keyboard and mouse. From your own command they run; from the AI brain they ask first."""
import re
from simba.core import undo
from simba.windows import keys
from . import tool

# Whole words only, so "Outlook" or "Book" do not count as "ok".
RISKY = re.compile(r"\b(delete|remove|send|submit|buy|pay|purchase|order|format|erase|reset|uninstall|"
                   r"confirm|transfer|accept|agree)\b", re.I)
# Even your own spoken command is checked for these, in case you were misheard.
DANGER = re.compile(r"\b(delete|format|buy|pay|purchase|erase|uninstall)\b", re.I)
MESSAGING = re.compile(r"outlook|mail|teams|whatsapp|telegram|slack|messag|chat", re.I)

def type_text(text):
    keys.focus_last(); keys.type_text(text)
    window = keys.last_window
    def erase():
        if keys.foreground() != window:
            raise ValueError("you are in a different window now")
        for _ in range(len(text)):
            keys.press("backspace")
    undo.push("typing", erase)
    return "Typed it."

def press_keys(combination):
    keys.parse_keys(combination)
    keys.focus_last(); keys.press(combination)
    return f"Pressed {combination}."

def press_risk(args, direct):
    codes = set(keys.parse_keys(args["combination"]))
    if {0x10, 0x2E} <= codes:                          # Shift+Delete removes for good
        return "confirm"
    if direct:
        return "safe"
    if 0x2E in codes or {0x12, 0x73} <= codes or (0x5B in codes and codes & {0x52, 0x58}):
        return "confirm"                               # delete, close, Run box, admin menu
    if 0x0D in codes and (keys.in_terminal() or MESSAGING.search(keys.window_title())):
        return "confirm"                               # would run a command or send a message
    return "brain"

def type_risk(args, direct):
    return "confirm" if not direct and keys.in_terminal() else ("safe" if direct else "brain")

def click_risk(args, direct):
    return "confirm" if (DANGER if direct else RISKY).search(args["name"]) else ("safe" if direct else "brain")

def mouse(action):
    action = action.lower()
    if action in ("click", "right click", "double click"):
        keys.click("right" if action == "right click" else "left", 2 if action == "double click" else 1)
    elif action in ("scroll up", "scroll down"):
        keys.scroll(action.split()[1])
    elif action.startswith("move "):
        keys.move(action.split()[1])
    else:
        return "Use click, right click, double click, scroll up, scroll down or move left."
    return f"Done: {action}."

TOOLS = [
    tool("type_text", "Type text into the current app", type_text, {"text": "what to type"}, type_risk),
    tool("press_keys", "Press a key or shortcut", press_keys, {"combination": "e.g. ctrl s, enter"}, press_risk),
    tool("mouse", "Mouse action at the pointer", mouse,
         {"action": "click, right click, double click, scroll up, scroll down, move left/right/up/down"}, "brain"),
    tool("click_button", "Click a button, link, tab or menu by its visible name", keys.click_button,
         {"name": "the visible name"}, click_risk),
]
