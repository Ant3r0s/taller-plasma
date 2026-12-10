#!/usr/bin/env python3
"""Install the Taller components for the current Linux user."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import shutil
import re
import sys
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
PAYLOAD = ROOT / "payload"


def destination(path, home):
    kind, *parts = path.relative_to(PAYLOAD).parts
    parent = home / (".config/systemd/user" if kind == "units" else f".local/{kind}")
    return parent.joinpath(*parts)


def install(home, dry_run):
    backup = home / ".local/state/taller/instalacion" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    for path in sorted(PAYLOAD.rglob("*")):
        if not path.is_file():
            continue
        target = destination(path, home)
        if dry_run:
            print(target.relative_to(home))
            continue
        if target.is_file() or target.is_symlink():
            previous = backup / target.relative_to(home)
            previous.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, previous, follow_symlinks=False)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = path.read_bytes()
        if path.suffix not in {".png", ".jpg", ".jpeg", ".wav", ".ogg"}:
            data = data.replace(b"@TALLER_HOME@", os.fsencode(home))
            data = re.sub(rb"/usr/bin/python\b", lambda _: os.fsencode(sys.executable), data)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as staged:
            staged.write(data)
            pending = Path(staged.name)
        pending.chmod(path.stat().st_mode & 0o777)
        pending.replace(target)
    return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Lista los destinos sin escribir archivos.")
    parser.add_argument("--activate", action="store_true", help="Inicia los agentes y los atajos.")
    parser.add_argument("--desktop", action="store_true", help="Aplica colores, iconos, fondo, barra y widgets del Taller.")
    args = parser.parse_args()
    home = Path.home()
    if not args.dry_run and os.geteuid() == 0:
        parser.error("Ejecuta el instalador como usuario normal.")
    backup = install(home, args.dry_run)
    if args.dry_run:
        return
    print(f"Taller instalado. Copias de archivos previos: {backup}")
    if args.activate or args.desktop:
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
        subprocess.run(["systemctl", "--user", "enable", "--now", "taller-agentes.service", "taller-atajo.service"], check=True)
        subprocess.run(["kbuildsycoca6"], check=False)
    if args.desktop:
        for tool, option in (("plasma-apply-colorscheme","Taller"), ("plasma-apply-desktoptheme","taller")):
            subprocess.run([tool, option], check=True)
        for group, value in (("Icons","Taller"), ("Sounds","Taller")):
            subprocess.run(["kwriteconfig6","--file","kdeglobals","--group",group,"--key","Theme",value], check=True)
        profile = home / ".local/share/taller/profile.py"
        subprocess.run([sys.executable, str(profile), "--force"], check=True)
        subprocess.run(["systemctl", "--user", "enable", "--now", "taller-profile.timer"], check=True)


if __name__ == "__main__":
    main()
