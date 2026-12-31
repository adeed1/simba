"""Memory clean-up on the window thread only.

Python may run its garbage collector on any thread. If a background thread happens to collect an old
window, Qt crashes. So automatic collection is switched off and done here, on the main thread.
"""
import gc
from PySide6.QtCore import QObject, QTimer


class Cleanup(QObject):
    def __init__(self, parent):
        super().__init__(parent)
        gc.disable()
        self.turn = 0
        timer = QTimer(self, interval=2000)
        timer.timeout.connect(self.collect)
        timer.start()

    def collect(self):
        """Quick passes often, a full pass every half minute."""
        self.turn += 1
        gc.collect(2 if self.turn % 15 == 0 else 1)
