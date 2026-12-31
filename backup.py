"""Back up and restore what you have set up, without your keys."""
import copy
import json
import os
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from simba import config
from simba.core import reminders, teach
from simba.tools.folders import real
from simba.voice.wake_model import VOICE_FILE

EXTRA = {"memory.json": lambda: teach.FILE, "reminders.json": lambda: reminders.FILE, "voice_training.npz": lambda: VOICE_FILE,
         "commands.json": lambda: config.CONFIG / "commands.json", "routines.json": lambda: config.CONFIG / "routines.json"}
SKIP = ("tg_token", "pos", "last_day", "last_backup", "echo_delay", "mic_muted")           # secrets, and things tied to this PC
LIMIT = 20_000_000


def folder():
    place = real("Documents/Simba Backups")
    place.mkdir(parents=True, exist_ok=True)
    return place


def without_keys(settings):
    """A copy with every key and token emptied."""
    clean = copy.deepcopy({**config.DEFAULTS, **settings})      # defaults too, so a restore really resets them
    for name in SKIP:
        clean.pop(name, None)
    for item in clean.get("brains", []) + clean.get("voice_services", []) + list(clean.get("voice_options", {}).values()):
        if isinstance(item, dict) and item.get("key"):
            item["key"] = ""
    return clean


def secrets(settings):
    """Every key and token, so they can be removed from other text."""
    items = settings.get("brains", []) + settings.get("voice_services", []) + list(settings.get("voice_options", {}).values())
    found = [settings.get("tg_token", "")] + [i.get("key", "") for i in items if isinstance(i, dict)]
    return [s for s in found if len(s) >= 6]


def save(settings, automatic=False):
    name = f"Simba {'auto ' if automatic else ''}backup {datetime.now():%Y-%m-%d %H%M%S}.zip"
    path = folder() / name
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("simba-backup.json", json.dumps({"version": 1, "settings": without_keys(settings)}, indent=2))
        for inside, where in EXTRA.items():
            if where().exists():
                z.write(where(), inside)
    return path


def weekly(settings, keep=3):
    """Make an automatic copy once a week and keep the newest few."""
    last = settings.get("last_backup") or ""
    if last and datetime.now() - datetime.fromisoformat(last) < timedelta(days=7):
        return None
    path = save(settings, automatic=True)
    settings["last_backup"] = datetime.now().isoformat(timespec="seconds")
    settings.save()
    for old in sorted(folder().glob("Simba auto backup *.zip"))[:-keep]:
        old.unlink(missing_ok=True)
    return path


def restore(path, settings):
    """Put a backup back. Keys already on this PC are kept for services with the same name."""
    try:
        with zipfile.ZipFile(path) as z:
            sizes = {i.filename: i.file_size for i in z.infolist()}
            wanted = [n for n in EXTRA if n in sizes]
            if sum(sizes[n] for n in wanted + ["simba-backup.json"]) > LIMIT:
                raise ValueError
            new = json.loads(z.read("simba-backup.json"))["settings"]
            files = {n: z.read(n) for n in wanted}                 # only the names we know, never paths from the file
        if not isinstance(new, dict):
            raise ValueError
        for name in files:
            if name.endswith(".json"):
                json.loads(files[name])
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile):
        raise RuntimeError("That isn't a Simba backup, or it is damaged. Nothing was changed.") from None
    new = {k: v for k, v in new.items() if k in config.DEFAULTS and type(v) in (type(config.DEFAULTS[k]), int, float)}
    for group in ("brains", "voice_services"):
        keys = {i["name"]: i.get("key", "") for i in settings.get(group, [])}
        for item in new.get(group, []):
            item["key"] = keys.get(item.get("name"), "")
    for engine, options in new.get("voice_options", {}).items():
        options["key"] = settings.get("voice_options", {}).get(engine, {}).get("key", "")
    settings.update(new)
    settings.save()
    for name, data in files.items():
        target = EXTRA[name]()
        temporary = Path(str(target) + ".new")
        temporary.write_bytes(data)
        os.replace(temporary, target)
