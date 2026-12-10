"""Additional Taller commands and conservative parsing for explicit multi-step orders."""
import re
import sys
import unicodedata
from pathlib import Path

import voice_commands
from forja import create_and_test

from city_core import execute as core_execute, fold, parse as core_parse, run, scoped

PLUS = Path.home() / ".local/share/taller"
WORD_NUMBERS = {"uno": "1", "dos": "2", "tres": "3", "cuatro": "4"}
LEAD = (
    r"(?:abre|bre|abra|busca(?:me)?|busque|buscar|busqua|envia|manda(?:lo|la)?|mueve(?:lo|la)?|lleva(?:lo|la)?|"
    r"ensena(?:me)?|muestra(?:me)?|dime|lista|arranca|inicia|deten|para|"
    r"activa|revisa|extrae|baja|sube|pausa|reanuda|crea|borra|"
    r"lee|anota|enciende|apaga|pon|cambia|estado|modo|guarda|graba|recupera|restaura|carga|trae(?:lo|la)?|maximiza(?:lo|la)?|minimiza(?:lo|la)?)\b"
)
CONNECTOR = re.compile(r"(?:\s*;\s*|\s*,\s*(?=y\b)|\s+(?:y\s+luego|luego|despues|y)\s+)(?=" + LEAD + ")", re.I)


def split_commands(text):
    text = unicodedata.normalize("NFC", text)
    folded = fold(text)
    starts = [0]
    ends = []
    for match in CONNECTOR.finditer(folded):
        ends.append(match.start())
        starts.append(match.end())
    ends.append(len(text))
    parts = [text[start:end].strip(" ,;.!") for start, end in zip(starts, ends)]
    return [part.removeprefix("y ").strip() for part in parts if part]


def parse(text, previous=None, context=""):
    text = unicodedata.normalize("NFC", text).strip().rstrip(".!?")
    plain = fold(text)
    extra = voice_commands.parse(text, plain, previous, context)
    if extra:
        return extra
    if plain in ("modo curro", "escena curro", "activa modo curro", "ponme a currar", "modo trabajo", "activa la escena curro"):
        return "system", "taller_scene", ("curro",), False
    if plain in ("modo sofa", "escena sofa", "activa modo sofa", "activa la escena sofa", "ponme modo sofa"):
        return "system", "taller_scene", ("sofa",), False
    if plain in ("diagnostico", "diagnostico del sistema", "diagnostico wifi", "revisa el wifi", "que le pasa al wifi"):
        return "system", "taller_health", (), False
    if re.fullmatch(r"(?:ensename|muestrame|dime) (?:como va|el estado de) docker", plain):
        return "docker", "containers", (), False
    if re.fullmatch(r"(?:dime|revisa|consulta|ensename|muestrame) (?:el )?estado del disco", plain):
        return "system", "disk", (), False
    if plain.startswith("estado git de "):
        repository = scoped(text[len("estado git de "):])
        if not repository.is_dir():
            raise ValueError("Indica la carpeta de un repositorio Git.")
        return "system", "taller_git", (str(repository),), False
    for prefix, action in (("busca en mis documentos ", "taller_search"), ("extrae texto de ", "taller_extract"),
                           ("lee en voz alta ", "taller_extract")):
        if plain.startswith(prefix):
            return "research", action, (text[len(prefix):],), False
    desk = re.fullmatch(r"(?:cambia|ve|salta) al escritorio (\d|uno|dos|tres|cuatro)(?: (?:del|en(?: el)?) (portatil|hdmi))?", plain)
    if desk:
        number = WORD_NUMBERS.get(desk[1], desk[1])
        if not 1 <= int(number) <= 4:
            raise ValueError("Elige un escritorio del 1 al 4.")
        return "system", "taller_desktop", (desk[2] or "activo", number), False
    move = re.fullmatch(r"(?:mueve|manda(?:lo|la)?|lleva(?:lo|la)?|envia)(?: (?:la ventana|chrome|el terminal))? al escritorio (\d|uno|dos|tres|cuatro)(?: (?:del|en(?: el)?) (portatil|hdmi))?", plain)
    if move:
        number = WORD_NUMBERS.get(move[1], move[1])
        if not 1 <= int(number) <= 4:
            raise ValueError("Elige un escritorio del 1 al 4.")
        app = "chrome" if "chrome" in plain or previous and previous[0] == "web" else ("terminal" if "terminal" in plain else "activa")
        return "system", "taller_move", (app, move[2] or "activo", number), False
    parsed = core_parse(text)
    if parsed and parsed[0] == "files" and parsed[1] in {"mkdir", "inbox"}:
        return (*parsed[:3], True)
    return parsed


def parse_chain(text, context=""):
    parts = split_commands(text)
    if len(parts) < 2:
        return None
    if len(parts) > 8:
        raise ValueError("Puedes encadenar hasta ocho pasos.")
    result = []
    for part in parts:
        previous = result[-1] if result else None
        spec = parse(part, previous, context)
        if previous and previous[:2] in (("web", "chrome"), ("web", "youtube_home")):
            continued = re.fullmatch(r"(?:busca(?:me)?|busque|buscar|busqua)\s+(.+)", fold(part))
            if continued and (spec is None or
                              (previous[1] == "youtube_home" and spec[:2] == ("web", "newspaper"))):
                destination = "youtube" if previous[1] == "youtube_home" else "search"
                spec = ("web", destination, (part[continued.start(1):].strip(),), False)
        if spec is None:
            raise ValueError(f"No reconozco este paso: «{part}». La cadena quedó sin iniciar.")
        if result and result[-1][:2] in (("web", "chrome"), ("web", "youtube_home")) and spec[:2] in (
                ("web", "youtube"), ("web", "search"), ("web", "newspaper"), ("web", "youtube_home")):
            if result[-1][1] == "youtube_home" and spec[1] == "search":
                spec = ("web", "youtube", *spec[2:])
            result.pop()
        result.append(spec)
    return result


def execute(job):
    agent, action, args, _, _ = job
    if action == "taller_project":
        return create_and_test(*args)
    if action == "taller_git":
        folder = scoped(args[0])
        git = ["/usr/bin/git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(folder)]
        root = scoped(run([*git, "rev-parse", "--show-toplevel"], timeout=7))
        return run([*git, "-C", str(root), "status", "--short", "--branch", "--untracked-files=no"], timeout=12)[:950]
    if action == "taller_mesa":
        return run([sys.executable, str(PLUS / "mesas.py"), *args], timeout=16)
    if action == "taller_scene":
        return run([sys.executable, str(PLUS / "workspace.py"), "scene", *args], timeout=20)
    if action == "taller_desktop":
        run([sys.executable, str(PLUS / "workspace.py"), "desk", *args], timeout=15)
        return f"KWin recibió el cambio al escritorio {args[-1]}."
    if action == "taller_move":
        run([sys.executable, str(PLUS / "workspace.py"), "move", *args], timeout=15)
        return f"KWin recibió la solicitud de mover la ventana al escritorio {args[-1]}."
    if action == "taller_health":
        return run([sys.executable, str(PLUS / "health.py"), "--texto"], timeout=14)
    if action == "taller_search":
        return run([sys.executable, str(PLUS / "archive.py"), "--buscar", *args], timeout=22)
    if action == "taller_extract":
        safe = str(scoped(args[0]))
        return run([sys.executable, str(PLUS / "archive.py"), "--extraer", safe], timeout=70)
    return core_execute(job)
