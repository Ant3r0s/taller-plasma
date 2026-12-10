#!/usr/bin/env python3
"""Small, fixed KWin actions used by the desktop picker and Taller scenes."""
import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from uuid import uuid4

HOME = Path.home()
STATE = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "taller-scene"
SCREENS = {"portatil": "eDP-1", "hdmi": "HDMI-A-1", "activo": ""}
SCENES = {
    "curro": (
        {"apps": ["org.kde.dolphin", "dolphin"], "screen": "eDP-1", "desk": 1,
         "launch": ["dolphin", str(HOME / "Documents")]},
        {"apps": ["alacritty"], "screen": "eDP-1", "desk": 1,
         "launch": ["alacritty", "--working-directory", str(HOME / "Documents")]},
        {"apps": ["google-chrome", "com.google.chrome", "google-chrome-stable"], "screen": "HDMI-A-1", "desk": 2,
         "launch": ["google-chrome-stable"]},
    ),
    "sofa": (
        {"apps": ["google-chrome", "com.google.chrome", "google-chrome-stable", "vlc", "org.videolan.vlc",
                  "mpv", "org.kde.haruna"], "screen": "HDMI-A-1", "desk": 1,
         "launch": ["google-chrome-stable"]},
    ),
}
SCRIPTING = ["qdbus6", "org.kde.KWin", "/Scripting"]


def kwin(code):
    label = "taller-" + uuid4().hex
    with tempfile.NamedTemporaryFile(mode="w", suffix=".js", encoding="utf-8") as script:
        script.write(code)
        script.flush()
        result = subprocess.run([*SCRIPTING, "org.kde.kwin.Scripting.loadScript", script.name, label],
                                capture_output=True, text=True, timeout=5, check=True)
        number = int(result.stdout.strip())
        if number < 0:
            raise RuntimeError("KWin no cargó el ajuste.")
        try:
            subprocess.run(["qdbus6", "org.kde.KWin", f"/Scripting/Script{number}",
                            "org.kde.kwin.Script.run"], timeout=5, check=True)
        finally:
            subprocess.run([*SCRIPTING, "org.kde.kwin.Scripting.unloadScript", label],
                           timeout=5, stdout=subprocess.DEVNULL, check=False)


def desktop(screen, number):
    kwin(f"""
const wanted = {json.dumps(SCREENS[screen])};
const output = workspace.screens.find(s => s.name === wanted) || workspace.activeScreen;
const desktop = workspace.desktops[{number - 1}];
if (output && desktop) workspace.setCurrentDesktopForScreen(desktop, output);
""")


def move(app, number, screen):
    match = {"chrome": ["google-chrome", "com.google.chrome", "google-chrome-stable"],
             "terminal": ["alacritty", "org.kde.konsole", "konsole"], "activa": []}[app]
    kwin(f"""
const matches = {json.dumps(match)};
const desktop = workspace.desktops[{number - 1}];
const window = matches.length
    ? workspace.stackingOrder.slice().reverse().find(w => w.normalWindow && [w.resourceClass, w.desktopFileName]
        .some(value => matches.includes(String(value).toLowerCase())))
    : workspace.activeWindow;
const output = workspace.screens.find(s => s.name === {json.dumps(SCREENS[screen])})
               || (window ? window.output : workspace.activeScreen);
if (window && window.normalWindow && output && desktop) {{
    if (window.output !== output) workspace.sendClientToScreen(window, output);
    window.desktops = [desktop];
}}
""")


def arrange(name, select):
    dock = name == "sofa"
    kwin(f"""
const specs = {json.dumps(SCENES[name])};
const select = {json.dumps(select)};
const screen = name => workspace.screens.find(s => s.name === name)
                       || workspace.screens.find(s => s.name === "eDP-1") || workspace.activeScreen;
const list = workspace.stackingOrder.slice().reverse();
for (const [index, spec] of specs.entries()) {{
    const output = screen(spec.screen);
    const desk = workspace.desktops[spec.desk - 1];
    if (!output || !desk) continue;
    const window = list.find(w => w.normalWindow && [w.resourceClass, w.desktopFileName]
        .some(value => spec.apps.includes(String(value).toLowerCase())));
    if (!window) continue;
    if (window.output !== output) workspace.sendClientToScreen(window, output);
    window.desktops = [desk];
    if (window.fullScreen) continue;
    const area = workspace.clientArea(KWin.MaximizeArea, output, desk);
    if ({str(dock).lower()} || spec.screen === "HDMI-A-1") {{
        window.frameGeometry = area;
    }} else {{
        const width = Math.floor(area.width / 2);
        area.x += index * width;
        area.width = width;
        window.frameGeometry = area;
    }}
}}
if (select) {{
    const laptop = screen("eDP-1");
    const external = workspace.screens.find(s => s.name === "HDMI-A-1");
    if (laptop) workspace.setCurrentDesktopForScreen(workspace.desktops[0], laptop);
    if (external) workspace.setCurrentDesktopForScreen(workspace.desktops[{0 if dock else 1}], external);
}}
""")


def scene(name, reopen=False):
    if not reopen:
        STATE.write_text(name)
        for spec in SCENES[name]:
            procname = Path(spec["launch"][0]).name
            names = {"google-chrome-stable": "chrome", "alacritty": "alacritty", "dolphin": "dolphin"}
            found = subprocess.run(["pgrep", "-x", names[procname]], stdout=subprocess.DEVNULL).returncode == 0
            if not found:
                subprocess.Popen(spec["launch"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
    arrange(name, True)
    if not reopen:
        time.sleep(2)
        arrange(name, False)
    return f"Escena {'Sofá' if name == 'sofa' else 'Curro'} aplicada a las ventanas disponibles."


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("desk", "move"):
        cmd = commands.add_parser(action)
        if action == "move":
            cmd.add_argument("app", choices=("chrome", "terminal", "activa"))
        cmd.add_argument("screen", choices=SCREENS)
        cmd.add_argument("number", type=int, choices=range(1, 5))
    cmd = commands.add_parser("scene")
    cmd.add_argument("name", choices=SCENES)
    commands.add_parser("reapply")
    args = parser.parse_args()
    if args.action == "desk":
        desktop(args.screen, args.number)
    elif args.action == "move":
        move(args.app, args.number, args.screen)
    elif args.action == "scene":
        print(scene(args.name))
    elif STATE.is_file():
        name = STATE.read_text().strip()
        if name in SCENES:
            print(scene(name, reopen=True))


if __name__ == "__main__":
    main()
