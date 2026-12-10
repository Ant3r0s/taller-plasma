#!/usr/bin/env python3
"""Named KWin window layouts and actions for the window that preceded Taller."""
import argparse
import datetime
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

from bridge import run

VAULT = Path.home() / ".local/state/taller/mesas"
SCREENS = {"hdmi": "HDMI-A-1", "portatil": "eDP-1"}
UUID = re.compile(r"\{?[0-9a-fA-F-]{36}\}?")
HELPERS = """
const identity = w => String(w.internalId);
const app = w => String(w.desktopFileName || w.resourceClass).toLowerCase();
const valid = w => w && w.normalWindow && !w.transient && !w.skipTaskbar &&
    app(w) && !app(w).startsWith("taller-") && !String(w.resourceClass).startsWith("taller-") &&
    !["plasmashell", "krunner", "spectacle", "org.kde.spectacle"].includes(app(w)) &&
    (!w.activities.length || w.activities.includes(workspace.currentActivity));
const windows = workspace.stackingOrder.filter(valid);
const desks = workspace.desktops;
const displays = workspace.screens;
const active = workspace.activeScreen || displays[0];
const onScreen = (w, output) => w.output === output &&
    (w.onAllDesktops || w.desktops.includes(workspace.currentDesktopForScreen(output)));
function find(target, application) {
    if (target) return windows.find(w => identity(w) === target);
    if (application) return windows.slice().reverse().find(w =>
        [app(w), String(w.resourceClass).toLowerCase()].some(name => application.includes(name)));
    if (valid(workspace.activeWindow)) return workspace.activeWindow;
    return windows.slice().reverse().find(w => !w.minimized && onScreen(w, active));
}
function fraction(v, min, max) { return Math.min(max, Math.max(min, v)); }
"""


def normalize_name(name):
    key = unicodedata.normalize("NFKC", " ".join(name.strip().split()))
    if not re.fullmatch(r"[\w][\w -]{0,47}", key, re.UNICODE):
        raise ValueError("Usa de 1 a 48 letras, números, espacios o guiones para la mesa.")
    return key


def path_for(name):
    return VAULT / (normalize_name(name).casefold() + ".json")


def query(operation):
    return run(HELPERS + operation)


def context():
    result = query("""
const window = find("", null);
return {window: window ? identity(window) : "", display: active ? active.name : ""};
""")
    return result["window"]


def target_id(value):
    return value if UUID.fullmatch(value or "") else ""


def save(name, window=None):
    key = normalize_name(name)
    if path_for(key).exists():
        raise ValueError("Ya existe esa mesa. Elige otro nombre para guardar esta versión.")
    target = target_id(window)
    if window and not target:
        raise ValueError("No hay una ventana seleccionada.")
    only = window is not None
    data = query(f"""
const wanted = {json.dumps(target)};
const selected = {json.dumps(only)} ? [find(wanted, null)].filter(Boolean) : windows;
const snapshot = selected.slice(-100).map(w => {{
    const list = w.desktops.map(d => desks.indexOf(d)).filter(n => n >= 0);
    const area = workspace.clientArea(KWin.MaximizeArea,w.output,w.desktops[0] || desks[0]);
    const g = w.frameGeometry;
    return {{
        id: identity(w), app: app(w), screen: w.output.name,
        desks: w.onAllDesktops ? [] : list, fullscreen: w.fullScreen, minimized: w.minimized,
        rect: [(g.x-area.x)/area.width,(g.y-area.y)/area.height,g.width/area.width,g.height/area.height]
    }};
}}).filter(record => record.rect.every(Number.isFinite));
return {{windows: snapshot}};
""")
    if not data["windows"]:
        raise ValueError("No hay ventanas normales para guardar en esa mesa.")
    VAULT.mkdir(mode=0o700, parents=True, exist_ok=True)
    data.update(name=key, version=1, saved=datetime.datetime.now().astimezone().isoformat(timespec="seconds"))
    # Write atomically and fail if another invocation has just saved the same name.
    with tempfile.NamedTemporaryFile(mode="w", dir=VAULT, encoding="utf-8", delete=False) as staged:
        try:
            json.dump(data, staged, ensure_ascii=False, indent=2)
            staged.flush()
            os.link(staged.name, path_for(key))
        except FileExistsError as error:
            raise ValueError("Esa mesa ya existe.") from error
        finally:
            Path(staged.name).unlink(missing_ok=True)
    return f"Mesa «{key}» guardada · {len(data['windows'])} ventanas."


def profiles():
    result = []
    for path in sorted(VAULT.glob("*.json")):
        try:
            data = json.loads(path.read_text())
            if data.get("version") == 1 and path_for(data["name"]) == path:
                result.append((data["name"], len(data["windows"])))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return result


def restore(name):
    profile = path_for(name)
    if not profile.is_file():
        raise ValueError(f"No hay una mesa guardada con el nombre «{name}».")
    data = json.loads(profile.read_text())
    records = data["windows"][:100]
    for record in records:
        if len(record["rect"]) != 4 or not all(isinstance(n, (float, int)) and math.isfinite(n) for n in record["rect"]):
            raise ValueError("La mesa contiene una geometría inválida.")
    result = query(f"""
const records = {json.dumps(records, ensure_ascii=True)};
const used = new Set();
const matching = new Map();
// Reserve same-session matches before fallback by application.
for (const record of records) {{
    const w = windows.find(w => identity(w) === record.id && app(w) === record.app && !used.has(identity(w)));
    if (w) {{ matching.set(record,w); used.add(identity(w)); }}
}}
let moved = 0, fallback = 0;
for (const record of records) {{
    let w = matching.get(record);
    if (!w) {{
        w = windows.find(w => !used.has(identity(w)) && app(w) === record.app);
        if (!w) continue;
        used.add(identity(w));
    }}
    let output = displays.find(o => o.name === record.screen);
    if (!output) {{
        output = displays.find(o => o.name === "eDP-1") || active;
        fallback++;
    }}
    const targets = record.desks.map(i => desks[i]).filter(Boolean);
    const primary = targets[0] || workspace.currentDesktopForScreen(output) || desks[0];
    const area = workspace.clientArea(KWin.MaximizeArea,output,primary);
    const [x,y,width,height] = record.rect;
    const ww = Math.round(fraction(width * area.width, Math.min(140,area.width),area.width));
    const hh = Math.round(fraction(height * area.height, Math.min(100,area.height),area.height));
    const xx = Math.round(area.x + fraction(x * area.width,0,area.width - ww));
    const yy = Math.round(area.y + fraction(y * area.height,0,area.height - hh));
    if (w.output !== output) workspace.sendClientToScreen(w, output);
    w.desktops = record.desks.length ? (targets.length ? targets : [primary]) : [];
    if (w.fullScreen && !record.fullscreen) w.fullScreen = false;
    if (!record.fullscreen) {{
        const fills = Math.abs(width - 1) < 0.016 && Math.abs(height - 1) < 0.016 &&
                         Math.abs(x) < 0.016 && Math.abs(y) < 0.016;
        w.setMaximize(fills,fills);
        if (!fills && !w.fullScreen) {{
            area.x = xx;
            area.y = yy;
            area.width = ww;
            area.height = hh;
            w.frameGeometry = area;
        }}
    }}
    if (record.fullscreen && w.fullScreenable) w.fullScreen = true;
    if (w.minimizable) w.minimized = record.minimized;
    moved++;
}}
return {{moved, fallback}};
""")
    missing = len(records) - result["moved"]
    response = f"Mesa «{data['name']}» · {result['moved']} ventanas colocadas."
    if result["fallback"]:
        response += f" {result['fallback']} adaptadas a la pantalla disponible."
    if missing:
        response += f" {missing} ventanas requieren abrir su aplicación."
    return response


def manipulate(action, screen="", desk=None, window="", application=""):
    if window and not target_id(window):
        raise ValueError("Selecciona la ventana antes de activar Taller.")
    app_ids = {"chrome":["google-chrome","google-chrome-stable","com.google.chrome"],
               "terminal":["alacritty","konsole","org.kde.konsole"], "":None}
    result = query(f"""
const target = {json.dumps(target_id(window))};
const w = find(target,{json.dumps(app_ids[application])});
if (!w) return {{error: "No encontré esa ventana. Selecciónala y vuelve a invocar Taller."}};
const mode = {json.dumps(action)};
const screen = {json.dumps(SCREENS.get(screen, ""))};
const output = screen ? displays.find(o => o.name === screen) : (mode === "aqui" ? active : w.output);
if (!output) return {{error: "Esa pantalla no está conectada."}};
const index = {json.dumps(desk - 1 if desk is not None else -1)};
const d = index >= 0 ? desks[index] : workspace.currentDesktopForScreen(output);
if (!d) return {{error: "No existe ese escritorio."}};
if (w.output !== output) workspace.sendClientToScreen(w, output);
if (mode === "mueve" || mode === "aqui") w.desktops = [d];
if (mode === "aqui") {{
    w.minimized = false;
    workspace.activeWindow = w;
}}
if (mode === "minimiza" && w.minimizable) w.minimized = true;
if (mode === "maximiza") w.setMaximize(true,true);
if (mode === "restaura") w.setMaximize(false,false);
if (mode === "izquierda" || mode === "derecha") {{
    if (w.fullScreen) w.fullScreen = false;
    w.setMaximize(false,false);
    const area = workspace.clientArea(KWin.MaximizeArea,output,w.desktops[0] || d);
    const half = Math.floor(area.width / 2);
    if (mode === "derecha") area.x += half;
    area.width = half;
    w.frameGeometry = area;
}}
return {{screen: output.name, desk: index + 1}};
""")
    if action in ("mueve", "aqui"):
        target_screen = "HDMI" if result["screen"] == SCREENS["hdmi"] else "portátil"
        return f"Ventana en {target_screen}" + (f" · escritorio {result['desk']}." if result["desk"] else ".")
    return {"izquierda":"Ventana a la izquierda.", "derecha":"Ventana a la derecha.",
            "maximiza":"Ventana maximizada.", "minimiza":"Ventana minimizada.", "restaura":"Tamaño de ventana restaurado."}[action]


def gui():
    from PyQt6.QtWidgets import (QApplication,QComboBox,QGridLayout,QLabel,QLineEdit,QPushButton,QWidget)
    app = QApplication(sys.argv[:1])
    app.setDesktopFileName("taller-mesas")
    win = QWidget()
    win.setWindowTitle("Mesas guardadas · Taller")
    layout = QGridLayout(win)
    title = QLabel("Mesas guardadas")
    title.setStyleSheet("font: bold 22px 'DejaVu Serif'; color:#e4b789")
    layout.addWidget(title,0,0,1,2)
    name = QLineEdit()
    name.setPlaceholderText("Nombre de la nueva mesa")
    names = QComboBox()
    add = QPushButton("Guardar mesa")
    load = QPushButton("Recuperar mesa")
    result = QLabel("Guarda el tamaño, la pantalla y el escritorio de tus ventanas abiertas.")
    result.setWordWrap(True)
    layout.addWidget(name,1,0); layout.addWidget(add,1,1)
    layout.addWidget(names,2,0); layout.addWidget(load,2,1)
    layout.addWidget(result,3,0,1,2)

    def update():
        names.clear()
        for label, count in profiles():
            names.addItem(f"{label} · {count} ventanas",label)
        load.setEnabled(names.count() > 0)

    def operation(callback):
        try:
            result.setText(callback())
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            result.setText(str(error))
        update()

    add.clicked.connect(lambda: operation(lambda: save(name.text())))
    load.clicked.connect(lambda: operation(lambda: restore(names.currentData())))
    update()
    win.resize(530,165)
    win.show()
    return app.exec()


def main():
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="action")
    subs.add_parser("context")
    subs.add_parser("lista")
    store = subs.add_parser("guarda")
    store.add_argument("name")
    store.add_argument("--window")
    load = subs.add_parser("recupera")
    load.add_argument("name")
    command = subs.add_parser("ventana")
    command.add_argument("mode", choices=("mueve","aqui","izquierda","derecha","maximiza","minimiza","restaura"))
    command.add_argument("--screen", choices=("",*SCREENS), default="")
    command.add_argument("--desk",type=int,choices=range(1,5))
    command.add_argument("--window",default="")
    command.add_argument("--app",choices=("","chrome","terminal"),default="")
    args = parser.parse_args()
    try:
        if args.action == "context": print(context())
        elif args.action == "lista": print("\n".join(f"{n} · {c} ventanas" for n,c in profiles()) or "Todavía no hay mesas guardadas.")
        elif args.action == "guarda": print(save(args.name,args.window))
        elif args.action == "recupera": print(restore(args.name))
        elif args.action == "ventana": print(manipulate(args.mode,args.screen,args.desk,args.window,args.app))
        else: return gui()
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as error:
        print(str(error),file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
