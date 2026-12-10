"""Recognize explicit Taller profiles and context-aware window requests."""
import re
WORDS = {"uno":1,"dos":2,"tres":3,"cuatro":4}
SCREENS = {"hdmi": "hdmi", "portatil": "portatil", "monitor grande": "hdmi", "pantalla grande": "hdmi"}
REF = r"(?:esta ventana|la ventana|esto|chrome|el terminal)"
SCREEN = r"(?:el )?(hdmi|portatil|monitor grande|pantalla grande)"


def parse(text, plain, previous, context):
    for pattern, kind in (
        (r"(?:guarda|graba|guarde) (?:esta |la )?mesa (?:como |con el nombre )?(.+)", "guarda"),
        (r"(?:guarda|graba) esta ventana como (.+)", "guarda_ventana"),
        (r"(?:recupera|restaura|carga|abre) (?:la )?mesa (?:guardada )?(.+)", "recupera"),
    ):
        result = re.fullmatch(pattern, plain)
        if result:
            name = text[result.start(1):].strip('\"“” ')
            args = (("guarda", name, "--window", context) if kind == "guarda_ventana" and context else
                    ("guarda", name, "--window", "") if kind == "guarda_ventana" else (kind,name))
            return "system", "taller_mesa", args, False
    if plain in ("lista mis mesas","mesas guardadas", "lista las mesas","que mesas tengo"):
        return "system", "taller_mesa", ("lista",), False

    kind = None
    target = ""
    desk = None
    movement = re.fullmatch(
        rf"(?:mueve(?:la|lo)?|manda(?:la|lo)?|pasa(?:la|lo)?|envia(?:la|lo)?)(?: ({REF}))? "
        rf"(?:al? escritorio (\d|uno|dos|tres|cuatro)(?: (?:del|del monitor|en) {SCREEN})?"
        rf"|al? {SCREEN}|a la (izquierda|derecha))", plain)
    state = re.fullmatch(rf"(maximiza|minimiza|restaura)(?:la|lo)?(?: ({REF}))?", plain)
    bring = re.fullmatch(rf"(?:trae(?:la|lo)?|recupera)\s+(?:({REF})\s+)?aqui", plain)
    if movement:
        kind = movement[5] or "mueve"
        target = movement[1] or ""
        desk = movement[2]
        screen = SCREENS.get(movement[3] or movement[4], "")
    elif state:
        kind, target = state[1], state[2] or ""
        screen = ""
    elif bring:
        kind, target = "aqui", bring[1] or ""
        screen = ""
    if not kind:
        return None
    if desk:
        desk = WORDS.get(desk, desk)
        if not 1 <= int(desk) <= 4:
            raise ValueError("El escritorio debe ser del 1 al 4.")
    explicit_app = {"chrome":"chrome","el terminal":"terminal"}.get(target)
    if not explicit_app and not target and previous and previous[0] == "web":
        explicit_app = "chrome"
    args = ["ventana", kind]
    if explicit_app:
        args += ["--app", explicit_app]
    elif context:
        args += ["--window", context]
    if screen:
        args += ["--screen", screen]
    if desk:
        args += ["--desk", str(desk)]
    return "system", "taller_mesa", tuple(args), False
