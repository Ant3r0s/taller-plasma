#!/usr/bin/env python3
"""Read installed application metadata for the Taller launcher."""
import configparser
import json
import os
import re
import shutil
from pathlib import Path

home = Path.home()
data_home = Path(os.environ.get("XDG_DATA_HOME", home / ".local/share"))
menu = data_home / "plasma/plasmoids/com.taller.menu/contents/assets"
roots = [data_home, *(Path(path) for path in os.environ.get(
    "XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if path)]
apps = []
seen = set()
desktops = set(os.environ.get("XDG_CURRENT_DESKTOP", "KDE").split(":"))
for root in roots:
    base = root / "applications"
    for path in base.rglob("*.desktop"):
        app_id = str(path.relative_to(base)).replace("/", "-")
        if app_id in seen or not re.fullmatch(r"[a-zA-Z0-9._+\-]+\.desktop", app_id):
            continue
        seen.add(app_id)
        try:
            config = configparser.ConfigParser(interpolation=None, strict=False)
            config.read(path, encoding="utf-8")
            entry = config["Desktop Entry"]
        except (OSError, KeyError, ValueError, configparser.Error):
            continue
        if entry.get("Type") != "Application" or not entry.get("Name") or not entry.get("Exec"):
            continue
        if entry.get("Hidden", "").lower() == "true" or entry.get("NoDisplay", "").lower() == "true":
            continue
        include = set(entry.get("OnlyShowIn", "").strip(";").split(";")) - {""}
        exclude = set(entry.get("NotShowIn", "").strip(";").split(";")) - {""}
        available = entry.get("TryExec")
        if (include and desktops.isdisjoint(include)) or desktops & exclude:
            continue
        if available and not shutil.which(available):
            continue
        asset = next((candidate for ext in (".png", ".svg")
                      if (candidate := menu / (app_id.removesuffix(".desktop") + ext)).is_file()), menu / "missing")
        apps.append({
            "id": app_id,
            "name": entry.get("Name[es]") or entry["Name"],
            "description": entry.get("GenericName[es]") or entry.get("GenericName", ""),
            "icon": asset.as_uri() if asset.is_file() else entry.get("Icon", "application-x-executable"),
        })

print(json.dumps(sorted(apps, key=lambda a: a["name"].casefold()), ensure_ascii=False))
