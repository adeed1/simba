"""Runs the Windows-only code against a pretend Windows, to catch mistakes in it."""
import ctypes
import sys
import types
from pathlib import Path
import pytest


class Function:
    def __init__(self, name, log):
        self.name, self.log = name, log

    def __call__(self, *args):
        self.log.append(self.name)
        return 1


class Library:
    def __init__(self, log):
        self._log = log

    def __getattr__(self, name):
        function = Function(name, self._log)
        setattr(self, name, function)
        return function


@pytest.fixture
def windows(monkeypatch):
    log = []
    libraries = types.SimpleNamespace(**{n: Library(log) for n in ("user32", "kernel32", "ole32", "shell32")})
    monkeypatch.setattr(ctypes, "windll", libraries, raising=False)
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)
    path = Path(__file__).parent.parent / "simba/windows/keys.py"
    module = types.ModuleType("fake_keys")
    exec(compile(path.read_text(encoding="utf-8").replace('WIN = os.name == "nt"', "WIN = True"), str(path), "exec"), module.__dict__)
    module.log = log
    return module


def test_every_keyboard_and_window_call(windows):
    k = windows
    for action in (lambda: k.press("alt f 4"), lambda: k.type_text("Hi 😀\nthere"), lambda: k.click("right", 2),
                   lambda: k.scroll("down"), lambda: k.move("left"), lambda: k.held(0xA3), k.remember_window, k.focus_last,
                   k.foreground, k.full_screen, k.idle_seconds, k.window_title, k.in_terminal, k.open_windows):
        action()
    assert k.log.count("SendInput") == 2 * 2 + 2 * 10 + 4 and "EnumWindows" in k.log


def test_closing_picks_the_right_windows(windows, monkeypatch):
    k = windows
    open_now = [(1, "Lions - Google Chrome", "chrome"), (2, "Chrome tips - Personal - Microsoft Edge", "msedge"),
                (3, "Calculator", "applicationframehost"), (4, "report.docx - Word", "winword"), (5, "Untitled - Notepad", "notepad")]
    monkeypatch.setattr(k, "open_windows", lambda: open_now)
    chosen = lambda name: [w[0] for w in k.choose_windows(name, open_now)]
    assert chosen("Chrome") == [1] and chosen("the calculator") == [3] and chosen("Word") == [4]
    assert chosen("edge") == [2] and chosen("notepad app") == [5] and chosen("spotify") == []
    k.last_window = 5
    assert k.close_windows("this window") == 1 and k.close_windows("everything") == 5 and k.close_windows("spotify") == 0


def test_key_names(windows):
    k = windows
    assert k.parse_keys("Alt F 4") == [0x12, 0x73] and k.parse_keys("control+shift s") == [0x11, 0x10, 0x53]
    assert k.names_keys("enter") and k.names_keys("ctrl s") and not k.names_keys("Save") and not k.names_keys("delete")


def test_start_with_windows(monkeypatch):
    from simba.windows import autostart
    store = {}
    class Key:
        def __enter__(self): return self
        def __exit__(self, *_): return False
    fake = types.SimpleNamespace(HKEY_CURRENT_USER=1, REG_SZ=1, OpenKey=lambda *a: Key(), CreateKey=lambda *a: Key(),
                                 SetValueEx=lambda key, name, _r, _t, value: store.update({name: value}),
                                 QueryValueEx=lambda key, name: (store[name], 1), DeleteValue=lambda key, name: store.pop(name))
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(autostart.os, "name", "nt")
    try:
        autostart.set_enabled(True)
        assert store["Simba"].endswith('Simba.pyw"') and autostart.enabled()
        autostart.set_enabled(False)
        assert not store
    finally:
        monkeypatch.undo()


def test_websites(monkeypatch):
    from simba.tools import apps
    opened = []
    monkeypatch.setattr(apps.os, "startfile", lambda *a: opened.append(a), raising=False)
    assert "Searching" in apps.open_site("youtube", "lions & tigers", "chrome")
    assert opened == [("chrome.exe", "open", "https://www.youtube.com/results?search_query=lions+%26+tigers")]
    apps.open_site("gmail"); assert opened[-1] == ("https://mail.google.com",)


def test_key_locking_calls_windows_correctly(monkeypatch):
    """A pretend crypt32 that fills the result the way Windows does."""
    from simba.windows import secrets
    keep, freed = [], []

    def scramble(source, _d, _e, _r, _p, flags, result):
        blob = source._obj
        data = bytes(b ^ 55 for b in ctypes.string_at(blob.data, blob.size))
        buffer = ctypes.create_string_buffer(data, len(data))
        keep.append(buffer)
        out = result._obj
        out.size, out.data = len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))
        assert flags == 1
        return 1
    free = lambda pointer: freed.append(pointer)
    windll = types.SimpleNamespace(crypt32=types.SimpleNamespace(CryptProtectData=scramble, CryptUnprotectData=scramble),
                                   kernel32=types.SimpleNamespace(LocalFree=free))
    monkeypatch.setattr(ctypes, "windll", windll, raising=False)
    monkeypatch.setattr(secrets, "lock_bytes", lambda d: secrets._dpapi(d, True))
    monkeypatch.setattr(secrets, "unlock_bytes", lambda d: secrets._dpapi(d, False))
    locked = secrets.lock("gsk_abc123")
    assert locked.startswith("dpapi:") and "abc123" not in locked and secrets.unlock(locked) == "gsk_abc123" and freed
    monkeypatch.setattr(secrets, "lock_bytes", lambda d: (_ for _ in ()).throw(AttributeError("no crypt32")))
    assert secrets.lock("gsk_abc123") == "gsk_abc123"
    monkeypatch.setattr(secrets, "lock_bytes", lambda d: b"rubbish that will not read back")
    assert secrets.lock("gsk_abc123") == "gsk_abc123"
