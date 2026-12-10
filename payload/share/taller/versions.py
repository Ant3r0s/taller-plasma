#!/usr/bin/env python3
"""Selective snapshots of Taller's Plasma appearance, bars and shortcuts."""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path

HOME = Path.home()
VAULT = HOME / ".local/state/taller/versiones"
PARTS = {
    "Apariencia": [".config/kdeglobals", ".config/plasmarc", ".config/kscreenlockerrc",
                   ".config/gtk-3.0/settings.ini", ".config/gtk-4.0/settings.ini"],
    "Barras y widgets": [".config/plasma-org.kde.plasma.desktop-appletsrc", ".config/plasmashellrc",
                         ".local/share/taller/profile.js"],
    "Atajos": [".config/kglobalshortcutsrc"],
}


def snapshot(label):
    VAULT.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + "_" + uuid.uuid4().hex[:5]
    dest = VAULT / name
    dest.mkdir(mode=0o700)
    for files in PARTS.values():
        for relative in files:
            source = HOME / relative
            if source.is_file():
                target = dest / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
    (dest / "manifest.json").write_text(json.dumps({"label": label}, ensure_ascii=False))
    return dest


def systemctl(*args, check=True):
    return subprocess.run(["systemctl", "--user", *args], check=check, timeout=15, capture_output=True)


def restore(dest, selection):
    dest = dest.resolve()
    if dest.parent != VAULT.resolve() or not (dest / "manifest.json").is_file():
        raise ValueError("Selecciona una versión del Taller.")
    copies = [(relative, dest / relative) for title in selection for relative in PARTS[title]
              if (dest / relative).is_file()]
    if not copies:
        raise ValueError("La versión no incluye los archivos seleccionados.")
    timer = systemctl("is-active", "taller-display.timer", check=False).returncode == 0
    running = systemctl("is-active", "plasma-plasmashell.service", check=False).returncode == 0
    try:
        if timer:
            systemctl("stop", "taller-display.timer")
        if running:
            systemctl("stop", "plasma-plasmashell.service")
        undo = snapshot("Antes de restaurar")
        replaced = []
        try:
            for relative, source in copies:
                target = HOME / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                staged = target.with_name(target.name + ".taller-" + uuid.uuid4().hex[:6])
                shutil.copy2(source, staged)
                os.replace(staged, target)
                replaced.append(relative)
        except OSError:
            for relative in replaced:
                old = undo / relative
                if old.is_file():
                    shutil.copy2(old, HOME / relative)
                else:
                    (HOME / relative).unlink(missing_ok=True)
            raise
    finally:
        if running:
            systemctl("start", "plasma-plasmashell.service", check=False)
        if timer:
            systemctl("start", "taller-display.timer", check=False)
    return undo


def gui():
    from PyQt6.QtWidgets import (QApplication, QCheckBox, QComboBox, QHBoxLayout, QInputDialog,
                                 QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget)
    app = QApplication([])
    app.setDesktopFileName("taller-versiones")
    window = QWidget()
    window.setWindowTitle("Versiones del Taller")
    layout = QVBoxLayout(window)
    layout.addWidget(QLabel("Guarda el escritorio o recupera solo lo que necesites."))
    versions = QComboBox()
    layout.addWidget(versions)
    checks = {name: QCheckBox(name) for name in PARTS}
    for control in checks.values():
        layout.addWidget(control)
    checks["Barras y widgets"].setChecked(True)
    row = QHBoxLayout()
    layout.addLayout(row)
    save = QPushButton("Guardar versión")
    load = QPushButton("Restaurar selección")
    row.addWidget(save)
    row.addWidget(load)

    def update():
        versions.clear()
        for manifest in sorted(VAULT.glob("*/manifest.json"), reverse=True):
            versions.addItem(manifest.parent.name.split("_")[0] + " · " + json.loads(manifest.read_text())["label"],
                             manifest.parent)
        load.setEnabled(versions.count() > 0)

    def create():
        label, ok = QInputDialog.getText(window, "Guardar versión", "Nombre")
        if ok and label.strip():
            snapshot(label.strip())
            update()

    def apply():
        selection = [name for name, check in checks.items() if check.isChecked()]
        if not selection:
            return
        if QMessageBox.question(window, "Restaurar versión", "Restaurar " + ", ".join(selection) + " y recargar Plasma?") != QMessageBox.StandardButton.Yes:
            return
        try:
            restore(versions.currentData(), selection)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            QMessageBox.warning(window, "No se pudo restaurar", str(error))
        update()

    save.clicked.connect(create)
    load.clicked.connect(apply)
    update()
    window.resize(515, 205)
    window.show()
    return app.exec()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--guardar")
    args = p.parse_args()
    if args.guardar:
        print(snapshot(args.guardar))
    else:
        raise SystemExit(gui())
