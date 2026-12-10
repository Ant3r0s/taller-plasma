#!/usr/bin/env python3
"""Read-only local diagnostics and alerts on Wi-Fi state changes."""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path

RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
LAST = RUNTIME / "taller-wifi.json"


def cmd(*command, limit=3):
    try:
        p = subprocess.run(command, capture_output=True, text=True, timeout=limit)
        return p.returncode, p.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def status():
    _, devices = cmd("nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device")
    wifi = next((line.split(":", 2) for line in devices.splitlines() if ":wifi:" in line), None)
    if not wifi:
        return "missing", "NetworkManager no muestra ninguna interfaz Wi-Fi."
    iface, _, state = wifi
    # The command inherits a Spanish locale in some sessions.
    if state.lower() not in ("connected", "conectado"):
        return "link", f"Wi-Fi {iface} · {state}. La interfaz no está enlazada."
    _, route = cmd("ip", "-4", "route", "show", "default", "dev", iface)
    gateway = re.search(r"\bvia ([0-9.]+)\b", route)
    if not gateway:
        return "route", f"Wi-Fi {iface} enlazado, sin puerta de enlace IPv4."
    ping, _ = cmd("ping", "-I", iface, "-c", "1", "-W", "1", gateway[1])
    dns, _ = cmd("getent", "ahostsv4", "example.com")
    if dns:
        return "dns", f"Wi-Fi {iface} enlazado. La prueba DNS no respondió."
    if ping:
        return "ok", f"Wi-Fi {iface} enlazado y DNS operativo. La puerta de enlace no responde a ICMP."
    return "ok", f"Wi-Fi {iface} · enlace, puerta de enlace y DNS operativos."


def report():
    _, wifi = status()
    return "\n\n".join([
        wifi,
        cmd("free", "-h")[1],
        "Presión de memoria, promedio de 10 s\n" + Path("/proc/pressure/memory").read_text().strip(),
        "Procesos con más RAM (KiB)\n" + "\n".join(cmd("ps", "-eo", "comm,rss", "--sort=-rss")[1].splitlines()[:8]),
    ])


def observe():
    state, message = status()
    previous = json.loads(LAST.read_text())["state"] if LAST.is_file() else None
    if state != previous and previous is not None:
        cmd("notify-send", "-a", "Taller", "-i", "taller-salud", "Vigía · Wi-Fi", message)
    tmp = LAST.with_suffix(".tmp")
    tmp.write_text(json.dumps({"state": state, "message": message}), encoding="utf-8")
    tmp.replace(LAST)


def gui():
    from PyQt6.QtCore import QProcess
    from PyQt6.QtWidgets import QApplication, QPushButton, QPlainTextEdit, QVBoxLayout, QWidget
    app = QApplication([])
    app.setDesktopFileName("taller-diagnostico")
    window = QWidget()
    window.setWindowTitle("Taller · Diagnóstico")
    layout = QVBoxLayout(window)
    output = QPlainTextEdit("Consultando enlace, DNS y memoria…")
    output.setReadOnly(True)
    layout.addWidget(output)
    refresh = QPushButton("Actualizar")
    layout.addWidget(refresh)
    process = QProcess(window)
    process.finished.connect(lambda: (output.setPlainText(bytes(process.readAllStandardOutput()).decode(errors="replace")), refresh.setEnabled(True)))
    def run():
        refresh.setEnabled(False)
        process.start("/usr/bin/python", [__file__, "--texto"])
    refresh.clicked.connect(run)
    window.resize(680, 460)
    window.show()
    run()
    return app.exec()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--observar", action="store_true")
    p.add_argument("--texto", action="store_true")
    a = p.parse_args()
    if a.observar:
        observe()
    elif a.texto:
        print(report())
    else:
        raise SystemExit(gui())
