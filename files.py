"""File tools. They only work inside your own user folder."""
import os, shutil
from simba.core import undo
from pathlib import Path
from . import tool
from .folders import real

DOCUMENTS = {".txt", ".md", ".csv", ".log", ".pdf", ".docx", ".xlsx", ".pptx",
             ".png", ".jpg", ".jpeg", ".gif", ".mp3", ".wav", ".mp4"}

def safe(path):
    """Resolve a path and refuse anything outside the user folder, hidden files or AppData."""
    home = Path.home().resolve()
    p = real(path)
    p = (p if p.is_absolute() else home / p).resolve()
    if p != home and home not in p.parents:
        raise ValueError("I only work inside your user folder.")
    if any(part.startswith(".") or part.lower() == "appdata" for part in p.relative_to(home).parts):
        raise ValueError("That is a protected settings location.")
    return p

def list_folder(folder="Documents"):
    items = sorted(safe(folder).iterdir())
    names = [i.name + ("/" if i.is_dir() else "") for i in items if not i.name.startswith(".")]
    return "\n".join(names[:100]) or "The folder is empty."

def find_files(name, folder="."):
    hits, seen = [], 0
    for root, dirs, files in os.walk(safe(folder)):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() != "appdata"]
        for f in files:
            if name.lower() in f.lower():
                hits.append(str(Path(root, f)))
        seen += len(files)
        if len(hits) >= 30 or seen > 50000:
            break
    return "\n".join(hits[:30]) or "Nothing found."

def make_folder(path):
    p = safe(path)
    new = not p.exists()
    p.mkdir(parents=True, exist_ok=True)
    if new:
        undo.push(f"making the folder {p.name}", p.rmdir)        # only works while it is empty
    return f"Folder ready: {p}"

def open_path(path):
    p = safe(path)
    if not p.exists():
        return "That doesn't exist."
    os.startfile(p)
    return f"Opened {p}"

def open_risk(args):
    p = safe(args["path"])
    return "safe" if p.is_dir() or p.suffix.lower() in DOCUMENTS else "confirm"

def move(source, destination):
    a, b = safe(source), safe(destination)
    if not a.exists():
        return "The source doesn't exist."
    if b.is_dir():
        b = b / a.name
    if b.exists():
        return "Something is already there, so I did not overwrite it."
    shutil.move(str(a), str(b))
    def back():
        if a.exists():
            raise ValueError("something else is there now")
        shutil.move(str(b), str(a))
    undo.push(f"moving {a.name}", back)
    return f"Moved to {b}"

def recycle(path):
    from send2trash import send2trash
    p = safe(path)
    if p == Path.home().resolve():
        return "I won't delete your whole user folder."
    send2trash(str(p))
    return f"Sent to the Recycle Bin: {p}"

def read_text(path):
    return safe(path).read_text(encoding="utf-8", errors="replace")[:6000]

TOOLS = [
    tool("list_folder", "List what is in a folder, e.g. Downloads", list_folder, {"folder": "folder path"}),
    tool("find_files", "Search file names", find_files, {"name": "part of the name", "folder": "where to look, . for everywhere"}),
    tool("make_folder", "Create a folder", make_folder, {"path": "e.g. Documents/Reports"}),
    tool("open_path", "Open a file or folder", open_path, {"path": "path"}, open_risk),
    tool("move_or_rename", "Move or rename a file or folder", move, {"source": "path", "destination": "new path"},
         lambda args, direct: "safe" if direct else "brain"),
    tool("delete_to_recycle_bin", "Delete by sending to the Recycle Bin", recycle, {"path": "path"}, "confirm"),
    tool("read_text_file", "Read a plain text file (its text is sent to the AI brain)", read_text, {"path": "path"}, "confirm"),
]
