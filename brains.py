"""Window for adding, testing and choosing AI brains."""
import threading
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QPushButton)
from simba.core import agent
from simba.core.brains import PRESETS


class BrainSettings(QDialog):
    tested = Signal(str)

    def __init__(self, cfg, save):
        super().__init__()
        self.cfg, self.save_config = cfg, save
        self.setWindowTitle("Brains")
        self.setMinimumWidth(500)
        form = QFormLayout(self)
        self.pick = QComboBox()
        form.addRow("Saved brains", self.pick)
        add = QHBoxLayout()
        add.addWidget(QLabel("Add:"))
        for name in PRESETS:
            b = QPushButton(name); b.setObjectName("quiet"); b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, n=name: self.new(n))
            add.addWidget(b)
        form.addRow(add)
        self.name, self.url, self.model, self.key = (QLineEdit() for _ in range(4))
        self.key.setEchoMode(QLineEdit.Password)
        for label, w in (("Name", self.name), ("Address", self.url), ("Model", self.model), ("Key", self.key)):
            form.addRow(label, w)
        self.fallback = QCheckBox("If the chosen brain fails, try the others")
        self.fallback.setToolTip("Your message is then sent to another service too.")
        self.fallback.setChecked(cfg.get("fallback", False))
        self.fallback.toggled.connect(self.set_fallback)
        form.addRow(self.fallback)
        row = QHBoxLayout()
        for label, action in (("Save and use", self.store), ("Test", self.test), ("Delete", self.delete)):
            b = QPushButton(label); b.setAutoDefault(False); b.clicked.connect(action)
            row.addWidget(b)
        form.addRow(row)
        self.status = QLabel(); self.status.setWordWrap(True); self.status.setTextFormat(Qt.PlainText)
        form.addRow(self.status)
        self.editing = None
        self.tested.connect(self.status.setText)
        self.pick.activated.connect(lambda _: self.load(self.pick.currentText()))
        self.refresh(cfg.get("active"))

    def find(self, name):
        return next((b for b in self.cfg["brains"] if b["name"] == name), None)

    def refresh(self, select):
        self.pick.clear()
        self.pick.addItems([b["name"] for b in self.cfg["brains"]])
        if self.find(select):
            self.pick.setCurrentText(select)
        if self.pick.count():
            self.load(self.pick.currentText())
        else:
            self.new("Groq")

    def load(self, name):
        b = self.find(name)
        self.editing = name
        for field, w in (("name", self.name), ("url", self.url), ("model", self.model), ("key", self.key)):
            w.setText(b.get(field, ""))

    def new(self, preset):
        self.editing = None
        name, n = preset, 2
        while self.find(name):
            name, n = f"{preset} {n}", n + 1
        self.name.setText(name)
        self.url.setText(PRESETS[preset][0]); self.model.setText(PRESETS[preset][1]); self.key.clear()
        self.status.setText("Fill in the key (Ollama needs none), then Save and use.")

    def current(self):
        return {"name": self.name.text().strip(), "url": self.url.text().strip(),
                "model": self.model.text().strip(), "key": self.key.text().strip()}

    def store(self):
        brain = self.current()
        if not (brain["name"] and brain["url"] and brain["model"]):
            self.status.setText("Name, address and model are needed.")
            return
        clash = self.find(brain["name"])
        if clash and brain["name"] != self.editing:
            self.status.setText("Another brain already has that name.")
            return
        old = self.find(self.editing) if self.editing else None
        if old:
            old.update(brain)
        else:
            self.cfg["brains"].append(brain)
        self.cfg["active"] = brain["name"]
        self.save_config(self.cfg)
        self.refresh(brain["name"])
        self.status.setText(f"Saved. Simba now uses {brain['name']}.")

    def delete(self):
        brain = self.find(self.editing)
        if not brain or QMessageBox.question(self, "Delete brain", f"Delete {brain['name']}?") != QMessageBox.Yes:
            return
        self.cfg["brains"].remove(brain)
        if self.cfg.get("active") == brain["name"]:
            self.cfg["active"] = self.cfg["brains"][0]["name"] if self.cfg["brains"] else ""
        self.save_config(self.cfg)
        self.refresh(self.cfg.get("active"))

    def set_fallback(self, on):
        self.cfg["fallback"] = on
        self.save_config(self.cfg)

    def test(self):
        brain = self.current()
        self.status.setText("Testing…")
        def work():
            try:
                agent.post(brain, {"model": brain["model"], "messages": [{"role": "user", "content": "Say OK"}]})
                result = "It works."
            except Exception as e:
                result = f"Not working: {e}"
            try:
                self.tested.emit(result)
            except RuntimeError:
                pass    # the window was closed
        threading.Thread(target=work, daemon=True).start()
