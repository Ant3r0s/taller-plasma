#!/usr/bin/env python3
"""Apply Taller's wallpaper, dock and widgets to the current monitor profile."""
import argparse
import json
from pathlib import Path
import subprocess

from PIL import Image, ImageOps

from bridge import run

DATA = Path(__file__).resolve().parent
WALLPAPERS = DATA.parent / "wallpapers/taller"
PLASMA = ["qdbus6", "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript"]


def apply(outputs, mode):
    wallpaper = {}
    WALLPAPERS.mkdir(parents=True, exist_ok=True)
    with Image.open(DATA / "panorama.png") as original:
        x0 = min(output["x"] for output in outputs)
        x1 = max(output["x"] + output["width"] for output in outputs)
        y0 = min(output["y"] for output in outputs)
        y1 = max(output["y"] + output["height"] for output in outputs)
        if mode == "solo":
            # Use a complete section of the workshop without needing a second display.
            canvas = ImageOps.fit(original, (x1-x0, y1-y0), centering=(.65,.53))
        else:
            canvas = ImageOps.fit(original, (x1-x0, y1-y0))
        for index, output in enumerate(outputs):
            x, y = output["x"]-x0, output["y"]-y0
            name = WALLPAPERS / f"{index}.jpg"
            canvas.crop((x,y,x+output["width"],y+output["height"])).convert("RGB").save(name,quality=92)
            wallpaper[str(index)] = name.as_uri()
    script = (DATA / "profile.js").read_text(encoding="utf-8")
    config = {"outputs": outputs, "wallpaper": wallpaper}
    for phase in ("retirar", "cuaderno", "mesa", "fondo", "dock"):
        header = "const options = " + json.dumps(config, ensure_ascii=True) + "; const phase = " + json.dumps(phase) + ";\n"
        subprocess.run([*PLASMA, header + script], check=True, timeout=12, stdout=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    outputs = run("""
return {screens:workspace.screens.map(s=>({name:s.name,x:s.geometry.x,y:s.geometry.y,
                                           width:s.geometry.width,height:s.geometry.height}))};
""")["screens"]
    if not outputs:
        return
    mode = "solo" if len(outputs) == 1 else "dual"
    state = WALLPAPERS / "profile.json"
    snapshot = json.dumps(outputs, sort_keys=True)
    if not args.force and state.is_file() and state.read_text() == snapshot:
        return
    apply(outputs, mode)
    state.write_text(snapshot)


if __name__ == "__main__":
    main()
