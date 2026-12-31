"""Your routines and own commands: read and write the two files safely."""
import json
import os
import shutil

from simba.core import commands


class Damaged(Exception):
    """The file has a typing mistake. It is never overwritten without your say."""


def load(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise Damaged(f"{path.name} has a typing mistake.") from None
    if not isinstance(data, dict):
        raise Damaged(f"{path.name} isn't laid out as a list of phrases.")
    return data


def save(path, data):
    """Write to a temporary file first, so a crash cannot leave half a file."""
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def start_fresh(path):
    """Keep the damaged file beside the new one."""
    shutil.copy2(path, path.with_suffix(".old"))
    save(path, {})


def phrase_problem(phrase, data, editing=None):
    """Why a phrase can't be used, or an empty string."""
    phrase = phrase.strip().lower()
    if not phrase:
        return "Type the words you will say."
    if commands.clean(phrase).lower() != phrase:
        return "Leave out \"Hey Simba\", \"please\" and full stops."
    if phrase in commands.SELF or phrase in commands.PHRASES or phrase in ("help", "routines"):
        return "Simba already uses those words."
    if phrase != editing and phrase in {k.lower() for k in data}:
        return "You already have that phrase."
    return ""


def step_problem(step):
    """Why Simba would not understand a step, or an empty string."""
    found = commands.parse(step.strip())
    if found is None:
        return "I don't understand this step. Write it as you would say it to me."
    return ""


def describe(spec):
    """One line that says what an entry does."""
    if isinstance(spec, list):
        return ", ".join(str(s) for s in spec)
    if isinstance(spec, dict) and "open" in spec:
        return f"opens {spec['open']}"
    if isinstance(spec, dict) and "run" in spec:
        return "runs " + " ".join(map(str, spec["run"]))
    return "(not understood)"
