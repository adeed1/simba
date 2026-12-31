"""The real Windows folders. OneDrive often moves Documents, Desktop and Pictures."""
import os
from pathlib import Path

KEYS = {"documents": "Personal", "desktop": "Desktop", "pictures": "My Pictures",
        "music": "My Music", "videos": "My Video",
        "downloads": "{374DE290-123F-4565-9164-39C4925E467B}"}

def real(path):
    """Turn a path starting with Documents, Desktop and so on into the real folder."""
    p = Path(path).expanduser()
    if p.is_absolute() or not p.parts or p.parts[0].lower() not in KEYS:
        return p
    name = p.parts[0].lower()
    base = Path.home() / name.title()
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                base = Path(os.path.expandvars(winreg.QueryValueEx(key, KEYS[name])[0]))
        except OSError:
            pass
    return base.joinpath(*p.parts[1:])
