"""Starts Simba."""
import os
import subprocess
import sys
from pathlib import Path
from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox
from simba import config
from simba.assistant import Assistant
from simba.ui.theme import style


RESTART = 77                                 # exit code that means "start me again"


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Simba")
    app.setQuitOnLastWindowClosed(False)
    settings = config.load()
    app.setStyleSheet(style(settings["text_size"], settings["theme"]))
    lock = QLockFile(str(Path.home() / ".simba_running.lock"))
    lock.setStaleLockTime(0)                 # valid for as long as this Simba runs
    if not lock.tryLock(100):
        QMessageBox.information(None, "Simba", "Simba is already running. Look beside the clock.")
        return
    assistant = Assistant(settings)
    settings.save()                      # locks any key that was still readable
    code = app.exec()
    assistant.tray.hide()
    lock.unlock()
    if sys.stdout:
        sys.stdout.flush()
    if code == RESTART:
        subprocess.Popen([sys.executable, str(config.ROOT / "Simba.pyw")])
    os._exit(code)                           # audio threads must not crash Simba while he closes
