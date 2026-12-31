import os, sys, tempfile
from pathlib import Path
os.environ["HOME"] = os.environ["USERPROFILE"] = tempfile.mkdtemp()     # never touch your real settings
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gc
import pytest
from PySide6.QtCore import QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication


def wait(ms):
    QTest.qWait(ms)


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def simba(app, monkeypatch):
    from simba import config
    from simba.assistant import Assistant
    from simba.windows import keys
    (Path.home() / "Documents").mkdir(exist_ok=True)
    config.FILE.unlink(missing_ok=True)
    s = config.load()
    s.update(voice=False, wake_on=False, interrupt=False, welcome=False)
    typed = []
    monkeypatch.setattr(keys, "type_text", typed.append)
    monkeypatch.setattr(keys, "press", lambda k: typed.append(f"<{k}>"))
    a = Assistant(s)
    a.typed, a.spoken = typed, []
    a.speaker.say = lambda text, keep=False: a.spoken.append(text)
    a.speaker.tone = lambda *_: None
    a.mic.start_dictation = lambda transcribe, hold=False: True
    a.mic.stop_dictation = lambda discard=False: None
    a.mic.set_override = lambda phrases: None
    yield a
    from PySide6.QtCore import QTimer
    for timer in a.findChildren(QTimer):
        timer.stop()
    a.tray.hide(); a.mascot.hide(); a.keyboard.combos.clear()
    if a.settings_window:
        a.settings_window.close()
    # free this Simba's windows and pictures, or a long test run fills the memory
    for window in QApplication.topLevelWidgets():
        window.close()
        window.deleteLater()
    a.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    gc.collect()


