"""Open, close, find, install and uninstall apps."""
import os, re, subprocess
from urllib.parse import quote_plus
from pathlib import Path
from . import tool

BUILT_IN = {"notepad": "notepad.exe", "calculator": "calc.exe", "explorer": "explorer.exe",
            "paint": "mspaint.exe", "task manager": "taskmgr.exe"}

def shortcuts():
    found = {}
    for base in (os.environ.get("ProgramData"), os.environ.get("APPDATA")):
        if base:
            for f in Path(base, "Microsoft/Windows/Start Menu/Programs").rglob("*.lnk"):
                if "uninstall" not in f.stem.lower():
                    found[f.stem.lower()] = f
    return found

LINKS = {"camera": "microsoft.windows.camera:", "settings": "ms-settings:", "calendar": "outlookcal:",
         "photos": "ms-photos:", "store": "ms-windows-store:", "microsoft store": "ms-windows-store:",
         "clock": "ms-clock:", "alarms": "ms-clock:"}
_start_apps = None

def start_apps():
    """Everything in the Start menu, including apps from the Microsoft Store."""
    global _start_apps
    if _start_apps is None:
        import json
        from .system import powershell
        try:
            data = json.loads(powershell("Get-StartApps | ConvertTo-Json -Compress"))
            data = data if isinstance(data, list) else [data]
            _start_apps = {a["Name"].lower(): a["AppID"] for a in data}
        except Exception:
            return {}
    return _start_apps

def pick(key, names):
    if key in names:
        return [key]
    words = [n for n in names if re.search(rf"\b{re.escape(key)}\b", n)]
    return words or [n for n in names if key in n]

def open_app(name):
    key = re.sub(r"^(the|my) | app(lication)?$", "", name.lower().strip(" ."))
    if key in BUILT_IN:
        os.startfile(BUILT_IN[key])
        return f"Opened {key}."
    if key in LINKS:
        os.startfile(LINKS[key])
        return f"Opened {key}."
    apps = shortcuts()
    matches = pick(key, apps)
    if len(matches) == 1:
        os.startfile(apps[matches[0]])
        return f"Opened {matches[0]}."
    store = start_apps()
    found = pick(key, store)
    if len(found) == 1 or (found and not matches):
        best = min(found, key=len)
        os.startfile("shell:AppsFolder\\" + store[best])
        return f"Opened {best}."
    return "Several apps match: " + ", ".join(matches[:10]) if matches else "I can't find that app."

def close_app(name):
    from simba.windows import keys
    count = keys.close_windows(name)
    if not count:
        return f"{name} isn't open."
    return f"Closed {name}." if count == 1 else f"Closed {name} ({count} windows)."

def close_risk(args, direct):
    every = args["name"].lower().strip() in ("everything", "all", "all windows", "all apps")
    return "confirm" if every else "safe" if direct else "brain"

SITES = {"youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
         "facebook": "https://www.facebook.com", "netflix": "https://www.netflix.com", "github": "https://github.com",
         "google maps": "https://maps.google.com", "whatsapp web": "https://web.whatsapp.com",
         "amazon": "https://www.amazon.com.au", "linkedin": "https://www.linkedin.com", "wikipedia": "https://en.wikipedia.org"}
SEARCHES = {"youtube": "https://www.youtube.com/results?search_query=", "google": "https://www.google.com/search?q=",
            "amazon": "https://www.amazon.com.au/s?k=", "wikipedia": "https://en.wikipedia.org/w/index.php?search=",
            "google maps": "https://www.google.com/maps/search/", "github": "https://github.com/search?q="}

def open_site(site, search="", browser=""):
    """Open a well-known site, or search on it."""
    key = site.lower().strip()
    if key not in SITES:
        return "I don't know that site."
    url = SEARCHES.get(key, SEARCHES["google"]) + quote_plus(search) if search else SITES[key]
    program = {"chrome": "chrome.exe", "google chrome": "chrome.exe", "edge": "msedge.exe",
               "microsoft edge": "msedge.exe", "firefox": "firefox.exe"}.get(browser.lower())
    try:
        if not program:
            raise OSError
        os.startfile(program, "open", url)
    except OSError:
        os.startfile(url)
    return f"Searching {key} for {search}." if search else f"Opened {key}."

def winget(*args, timeout=900):
    r = subprocess.run(["winget", *args], capture_output=True, text=True, timeout=timeout,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                       encoding="utf-8", errors="replace")
    out = "\n".join(l for l in (r.stdout + r.stderr).splitlines() if len(l.strip()) > 3)
    return f"winget exit code {r.returncode}\n{out[-2500:]}"

def check_id(app_id):
    if not re.fullmatch(r"[A-Za-z0-9][\w.\-+]*", app_id):
        raise ValueError("That isn't a valid winget package ID.")
    return app_id

def search_app(name):
    if name.startswith("-"):
        return "Give me an app name."
    return winget("search", "--query", name, "--source", "winget",
                  "--accept-source-agreements", "--disable-interactivity", timeout=90)

def install_app(app_id):
    return winget("install", "--id", check_id(app_id), "-e", "--source", "winget",
                  "--accept-source-agreements", "--disable-interactivity")

def uninstall_app(app_id):
    return winget("uninstall", "--id", check_id(app_id), "-e", "--disable-interactivity")

TOOLS = [
    tool("open_app", "Open an installed app", open_app, {"name": "app name"}),
    tool("close_app", "Close an app, like clicking its X", close_app, {"name": "app name, or everything"}, close_risk),
    tool("open_site", "Open a known website or search on it: " + ", ".join(SITES), open_site,
         {"site": "site name", "search": "what to search for, or empty", "browser": "chrome, edge or empty"}),
    tool("search_app_store", "Find the winget package ID of an app", search_app, {"name": "app name"}),
    tool("install_app", "Install an app with winget", install_app, {"app_id": "exact winget ID"}, "confirm"),
    tool("uninstall_app", "Uninstall an app with winget", uninstall_app, {"app_id": "exact winget ID"}, "confirm"),
]
