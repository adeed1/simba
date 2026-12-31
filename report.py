"""One text file that explains a problem, without your keys."""
import json
import platform
import sys
from datetime import datetime
from importlib import metadata
from pathlib import Path
from simba import config
from simba.core import agent, backup
from simba.tools.folders import real

PRIVATE = ("call_me", "words", "tg_user")                        # said to exist, but not shown


def tail(path, lines=60):
    try:
        return "\n".join(Path(path).read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
    except OSError:
        return "(none)"


def versions():
    found = []
    for name in ("PySide6", "faster-whisper", "piper-tts", "sherpa-onnx", "onnxruntime", "livekit", "numpy"):
        try:
            found.append(f"{name} {metadata.version(name)}")
        except metadata.PackageNotFoundError:
            found.append(f"{name} missing")
    return ", ".join(found)


def build(settings, entries, state):
    """entries: "What I heard". state: extra facts, as (name, value)."""
    shown = backup.without_keys(settings)
    for name in PRIVATE:
        if shown.get(name):
            shown[name] = "(set)"
    heard = "\n".join(f"{e.at} heard: {e.heard} | did: {e.did[:200]} | took: {e.took} | {e.engine} {e.stopped} {e.asked}"
                      for e in list(entries)[-30:])
    parts = [("Simba problem report", f"{datetime.now():%Y-%m-%d %H:%M}, Simba {config.APP_VERSION}"),
             ("Computer", f"{platform.platform()}, {platform.processor()}, Python {sys.version.split()[0]}\n{versions()}"),
             ("State", "\n".join(f"{k}: {v}" for k, v in state)), ("What I heard", heard or "(nothing)"),
             ("Actions and problems", tail(agent.LOG)), ("Start-up errors", tail(config.ROOT / "simba_error.txt")),
             ("Program log", tail(config.ROOT / "simba_log.txt")), ("Settings, keys removed", json.dumps(shown, indent=1))]
    text = "\n\n".join(f"== {title} ==\n{body}" for title, body in parts)
    for secret in backup.secrets(settings):                       # an error message may have repeated one
        text = text.replace(secret, "(key removed)")
    return text


def save(settings, entries, state):
    folder = real("Documents")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"Simba report {datetime.now():%Y-%m-%d %H%M%S}.txt"
    path.write_text(build(settings, entries, state), encoding="utf-8")
    return path
