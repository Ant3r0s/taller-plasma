import os
import re
import subprocess
import shutil
import unicodedata
from pathlib import Path
from urllib.parse import urlencode

HOME = Path.home()
ROOTS = tuple(HOME / name for name in ("Documents", "Documentos", "Downloads", "Descargas", "Desktop", "Escritorio"))
AGENTS = {
    "forge": ("FORJA", "Python · JavaScript · Lua", "#dbad70"),
    "web": ("NAVEGANTE", "Chrome · YouTube · búsquedas", "#e6b987"),
    "files": ("ARCHIVO", "Disco · carpetas · papelera", "#df957a"),
    "docker": ("OPERADOR", "Docker · contenedores", "#c5bc83"),
    "system": ("VIGÍA", "Sistema · Wi-Fi · red local", "#aaba8e"),
    "media": ("SONIDO", "Reproducción · volumen", "#e4c185"),
    "research": ("LECTOR", "Buscar texto · leer PDF", "#aab18f"),
}
HELP = ("Abre Chrome y busca en YouTube jazz · busca 20 minutos en YouTube · abre el 20 Minutos · "
        "busca en internet Vulkan · abre el contenedor redis · "
        "lista mis contenedores · estado del wifi · vecinos wifi · apaga el wifi · enciende el wifi · "
        "estado del disco · lista carpeta ~/Documents · "
        "crea carpeta ~/Documents/Prueba · mueve ~/Downloads/a.txt a ~/Documents/a.txt · "
        "anota en ~/Documents/nota.txt | texto · manda a la papelera ~/Downloads/a.txt · procesa la bandeja · "
        "pausa la música · siguiente canción · baja el volumen · busca en mis documentos inventario · lee archivo RUTA")


def fold(text):
    return "".join(char for char in unicodedata.normalize("NFD", text.lower())
                   if not unicodedata.combining(char))


def command_text(text):
    prefix = r"^(?:(?:oye|jarvis)[,\s]+|(?:navegante|archivo|operador|vig[ií]a|sonido|lector)\s*,\s*)+"
    return re.sub(prefix, "", text.strip(), flags=re.I)


def accepts(text):
    text = command_text(text)
    if text.startswith("/ciudad"):
        return True
    plain = fold(text).rstrip("?.")
    if plain in ("ciudad", "abre la ciudad", "abre neon city", "panel de agentes", "ayuda ciudad",
                 "ayuda agentes", "estado de agentes", "quien esta trabajando", "quien trabaja",
                 "ultimo resultado", "que hicieron los agentes"):
        return True
    if re.fullmatch(r"(confirma|cancela) (?:tarea )?#?\d+[.!]?", plain):
        return True
    try:
        return parse(text) is not None
    except ValueError:
        return True


def parse(text):
    text = text.strip().removeprefix("/ciudad ").strip()
    plain = fold(text)
    chrome = r"(?:abre|bre|abra|abrir)\s+(?:el\s+)?(?:chrome|chorme|crome|google chrome)"
    youtube = r"(?:youtube|you[ -]tube|yt|y\s+t)"
    search = r"(?:busca(?:me)?|busque|buscar|busqua)"
    then_search = rf"{chrome}(?:\s*,\s*(?:y\s+)?|\s+y\s+){search}"
    if re.fullmatch(chrome + r"[.!]?", plain):
        return "web", "chrome", (), False
    if re.fullmatch(rf"(?:abre|bre|abra|abrir)\s+(?:el\s+)?{youtube}[.!?]?", plain):
        return "web", "youtube_home", (), False
    if re.fullmatch(r"(?:(?:abre|abrir|busca(?:me)?)\s+)?(?:(?:el )?(?:periodico )?)(?:20|veinte)\s*minutos?[.!?]?", plain):
        return "web", "newspaper", (), False
    if re.fullmatch(rf"(?:{then_search}|{search})(?:\s+en\s+(?:{youtube}|internet|la web|google))?[.!?]?", plain):
        raise ValueError("¿Qué quieres buscar? Por ejemplo, «busca jazz en YouTube» o «abre el 20 Minutos».")
    for pattern, action in (
        (rf"(?:{then_search}|{search})\s+en\s+{youtube}\s+(.+)", "youtube"),
        (rf"(?:{then_search}|{search})\s+(.+?)\s+en\s+{youtube}", "youtube"),
        (rf"(?:en\s+{youtube}[, ]+{search}|{youtube})\s+(.+)", "youtube"),
        (rf"(?:{then_search}(?:\s+en\s+(?:internet|la web|google))?|{search}\s+en\s+(?:internet|la web|google)|web)\s+(.+)", "search"),
    ):
        match = re.fullmatch(pattern, plain)
        if match:
            return "web", action, (text[match.start(1):match.end(1)].strip(),), False
    media = {
        "pausa": "pause", "pausa la musica": "pause", "reanuda la musica": "play",
        "siguiente cancion": "next", "cancion anterior": "previous",
        "estado de la musica": "status", "silencia el audio": "mute",
        "sube el volumen": "up", "baja el volumen": "down",
    }
    if plain.rstrip("?.") in media:
        return "media", media[plain.rstrip("?.")], (), False
    volume = re.fullmatch(r"(?:pon|ajusta) (?:el )?volumen (?:al |a )?(\d{1,3})(?:\s*%)?[.!]?", plain)
    if volume:
        if int(volume[1]) > 100:
            raise ValueError("El volumen debe estar entre 0 y 100.")
        return "media", "volume", (volume[1],), False
    for prefix, action in (("busca en mis documentos ", "lookup"), ("lee archivo ", "read")):
        if plain.startswith(prefix):
            return "research", action, (text[len(prefix):],), False
    if plain in ("lista mis contenedores", "lista contenedores", "estado de docker", "contenedores"):
        return "docker", "containers", (), False
    if plain.rstrip("?.") in ("procesa la bandeja", "procesa la bandeja neon"):
        return "files", "inbox", (), False
    if plain.rstrip("?.") in ("apaga el wifi", "enciende el wifi"):
        return "system", "radio", ("off" if plain.startswith("apaga") else "on",), plain.startswith("apaga")
    if plain.rstrip("?.") in ("vecinos wifi", "vecinos de la red"):
        return "system", "neighbors", (), False
    match = re.fullmatch(r"(abre|arranca|inicia|para|deten) (?:el )?contenedor(?: de docker)? (.+)", plain)
    if match:
        return "docker", "stop" if match[1] in ("para", "deten") else "start", (text[match.start(2):],), match[1] in ("para", "deten")
    if plain.rstrip("?.") in ("estado del wifi", "estado de mi wifi", "estado de la red", "estado del sistema",
                             "estado del disco", "revision wifi", "revisa el wifi"):
        return "system", "disk" if "disco" in plain else ("system" if "sistema" in plain else "wifi"), (), False
    for prefix, action, confirm in (
        ("abre carpeta ", "open", False), ("lista carpeta ", "list", False),
        ("crea carpeta ", "mkdir", False), ("manda a la papelera ", "trash", True),
        ("elimina archivo ", "trash", True), ("borra archivo ", "trash", True),
        ("mueve ", "move", True), ("anota en ", "append", True),
    ):
        if plain.startswith(prefix):
            payload = text[len(prefix):]
            args = ()
            if action in ("move", "append"):
                separator = " a " if action == "move" else "|"
                args = tuple(item.strip() for item in payload.split(separator, 1))
                if len(args) != 2 or not all(args):
                    raise ValueError(f"Indica la ruta y el destino o texto separados por «{separator.strip()}».")
            return "files", action, args or (payload,), confirm
    return None


def run(command, timeout=15):
    result = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).strip()[-400:] or f"Error {result.returncode}.")
    return result.stdout.strip()


def scoped(value, writing=False):
    path = Path(value.strip().strip("'\"")).expanduser()
    if not path.is_absolute():
        raise ValueError("Indica una ruta absoluta o que empiece por «~/».")
    if path.is_symlink():
        raise ValueError("Selecciona la ruta real; el último componente es un enlace.")
    path = path.resolve()
    roots = [root.resolve() for root in ROOTS if root.is_dir()]
    if not any(root in path.parents or (not writing and root == path) for root in roots):
        raise ValueError("Usa Documentos, Descargas o Escritorio. La raíz de esas carpetas no admite cambios.")
    relative = path.relative_to(next(root for root in roots if root == path or root in path.parents))
    if any(part.startswith(".") for part in relative.parts):
        raise ValueError("Las rutas ocultas quedan fuera del agente de archivos.")
    return path


def identity(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino, info.st_mode, info.st_mtime_ns, info.st_size


def launch(command):
    subprocess.Popen(command, start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def prepare(spec):
    agent, action, args, confirmation = spec
    if agent == "files" and args:
        args = tuple(str(scoped(item, writing=action not in ("open", "list")))
                     if index == 0 or action == "move" else item
                     for index, item in enumerate(args))
        paths = args if action == "move" else args[:1]
        fingerprints = tuple(identity(Path(item)) for item in paths)
    else:
        fingerprints = ()
        if agent == "docker" and args and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", args[0]):
            raise ValueError("Indica el nombre exacto de un contenedor existente.")
    return agent, action, args, confirmation, fingerprints


def execute(job):
    agent, action, args, _, fingerprints = job
    if agent == "web":
        urls = {"youtube": "https://www.youtube.com/results?" + urlencode({"search_query": args[0] if args else ""}),
                "youtube_home": "https://www.youtube.com/",
                "newspaper": "https://www.20minutos.es/",
                "search": "https://duckduckgo.com/?" + urlencode({"q": args[0] if args else ""})}
        browser = shutil.which("google-chrome-stable") or shutil.which("google-chrome") or shutil.which("chromium")
        command = [browser or "xdg-open"]
        if action in urls or not browser:
            command.append(urls.get(action, "https://duckduckgo.com/"))
        browser = subprocess.Popen(command, start_new_session=True, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            if browser.wait(timeout=0.65):
                raise RuntimeError("Chrome no pudo aceptar la solicitud.")
        except subprocess.TimeoutExpired:
            pass
        if action == "newspaper":
            return "Envié la portada de 20 Minutos a Chrome."
        if action == "youtube_home":
            return "Envié YouTube a Chrome."
        if args:
            destination = "YouTube" if action == "youtube" else "DuckDuckGo"
            return f"Envié a Chrome la búsqueda de «{args[0]}» en {destination}."
        return "Solicitud enviada a Chrome."
    if agent == "docker":
        if action == "containers":
            return run(["docker", "ps", "-a", "--format", "{{.Names}} · {{.Status}}"]) or "No hay contenedores."
        matches = run(["docker", "ps", "-a", "--format", "{{.Names}}"]).splitlines()
        if args[0] not in matches:
            raise ValueError(f"No existe el contenedor «{args[0]}».")
        run(["docker", action, "--", args[0]], timeout=25)
        return f"{args[0]} · " + run(["docker", "inspect", "--format", "{{.State.Status}}", "--", args[0]])
    if agent == "system":
        if action == "disk":
            return run(["df", "-h", "/", str(HOME)])
        if action == "system":
            return run(["free", "-h"]) + "\n" + run(["uptime"])
        if action == "radio":
            run(["nmcli", "radio", "wifi", args[0]], timeout=6)
            return "Radio Wi-Fi: " + run(["nmcli", "radio", "wifi"], timeout=4)
        if action == "neighbors":
            devices = wifi_status().splitlines()
            interfaces = [line.split(":")[0] for line in devices if ":wifi:" in line]
            rows = [line for iface in interfaces for line in run(["ip", "neigh", "show", "dev", iface]).splitlines()]
            return "\n".join(rows[:30]) or "No hay vecinos Wi-Fi observados todavía."
        return wifi_status()
    if agent == "media":
        if action in ("mute", "up", "down", "volume"):
            target = "@DEFAULT_AUDIO_SINK@"
            if action == "mute":
                run(["wpctl", "set-mute", target, "toggle"])
            else:
                amount = {"up": "5%+", "down": "5%-"}.get(action, f"{args[0]}%" if args else "")
                run(["wpctl", "set-volume", "--limit", "1.0", target, amount])
            return run(["wpctl", "get-volume", target])
        return run(["playerctl", action]) or "Orden enviada al reproductor activo."
    if agent == "research":
        if action == "lookup":
            roots = list(dict.fromkeys(str(path.resolve()) for path in ROOTS if path.is_dir()))
            if not roots:
                return "No hay carpetas de búsqueda."
            command = ["timeout", "8s", "rg", "--no-config", "--files-with-matches",
                       "--fixed-strings", "--ignore-case", "--max-filesize", "1M",
                       "-g", "*.txt", "-g", "*.md", "-g", "*.csv", "-g", "*.rst",
                       "--", args[0], *roots]
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, errors="replace") as search:
                from itertools import islice
                matches = list(islice(search.stdout, 13))
                if len(matches) == 13:
                    search.terminate()
                code = search.wait()
            if not matches and code == 124:
                return "La búsqueda agotó sus 8 segundos."
            return "".join(matches[:12]).strip() or "No encontré ese texto."
        document = scoped(args[0])
        if not document.is_file():
            raise ValueError("Selecciona un archivo existente.")
        if document.suffix.lower() == ".pdf":
            if document.stat().st_size > 20_000_000:
                raise ValueError("El PDF supera los 20 MB.")
            content = run(["pdftotext", "-f", "1", "-l", "4", str(document), "-"], timeout=8)
        elif document.suffix.lower() in (".txt", ".md", ".csv", ".rst", ".log"):
            with document.open(encoding="utf-8", errors="replace") as source:
                content = source.read(700)
        else:
            raise ValueError("Usa un PDF, TXT, Markdown, CSV, RST o LOG.")
        return f"{document.name}\n" + (content[:700].strip() or "Sin texto extraíble en el extracto.")

    if action == "inbox":
        station = HOME / ".local/share/taller-estacion/main.py"
        return run(["/usr/bin/python", str(station), "inbox"], timeout=360) or "No hay archivos nuevos en la bandeja."
    path = scoped(args[0], writing=action not in ("open", "list"))
    if action in ("open", "list"):
        if not path.is_dir():
            raise ValueError("La ruta no es una carpeta.")
        if action == "open":
            launch(["dolphin", str(path)])
            return f"Solicitud enviada a Dolphin: {path}"
        from itertools import islice
        names = list(islice((entry.name for entry in path.iterdir() if not entry.name.startswith(".")), 31))
        return "\n".join(sorted(names[:30])) + ("\n… más entradas" if len(names) > 30 else "") or "Carpeta vacía."
    paths = (path, scoped(args[1], writing=True)) if action == "move" else (path,)
    if tuple(identity(item) for item in paths) != fingerprints:
        raise ValueError("La ruta cambió después de la solicitud. Vuelve a pedir la operación.")
    if action == "mkdir":
        path.mkdir()
    elif action == "trash":
        run(["gio", "trash", "--", str(path)])
    elif action == "move":
        run(["mv", "-T", "--update=none-fail", "--", *map(str, paths)])
    elif action == "append":
        if path.suffix.lower() not in (".md", ".txt") or (path.exists() and not path.is_file()):
            raise ValueError("Escribe en una nota .txt o .md.")
        with os.fdopen(os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600),
                       "a", encoding="utf-8") as note:
            note.write(args[1] + "\n")
    return f"{action}: " + " → ".join(map(str, paths))


def wifi_status():
    return run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device", "status"], timeout=4)


def wifi_snapshot():
    wifi = [line for line in wifi_status().splitlines() if ":wifi:" in line]
    return "; ".join(wifi) or "Sin interfaz Wi-Fi"
