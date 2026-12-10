"""Translate a reviewed plan into commands supported by the installed agents."""
import re
import unicodedata

TOOLS = {
    "youtube": ("buscar un tema en YouTube", "busca en YouTube {}", True),
    "web": ("buscar un tema en internet", "busca en internet {}", True),
    "portada": ("abrir la portada del periódico 20 Minutos", "abre el 20 Minutos", False),
    "documentos": ("buscar un tema en los documentos locales configurados", "busca en mis documentos {}", True),
    "wifi": ("consultar el estado de la conexión Wi-Fi", "estado del wifi", False),
    "disco": ("consultar el espacio de disco", "estado del disco", False),
    "sistema": ("consultar el estado y la memoria del equipo", "estado del sistema", False),
    "contenedores": ("listar contenedores, ver cuáles tengo o consultar Docker aunque no se diga Docker", "lista mis contenedores", False),
    "git": ("consultar el estado de Git en una carpeta indicada con ruta absoluta o ~/; la consulta es la ruta", "estado git de {}", True),
    "curro": ("activar la distribución de ventanas de trabajo, adaptada a las pantallas conectadas", "modo curro", False),
    "sofa": ("activar la distribución de ventanas para ver vídeos o escuchar música", "modo sofá", False),
    "pausa": ("pausar la reproducción", "pausa la música", False),
    "reanuda": ("reanudar la reproducción", "reanuda la música", False),
}

PLAN_PROMPT = (
    "Eres el planificador del Taller. Convierte la petición en hasta ocho acciones en el orden solicitado. "
    "Revisa toda la petición: cada acción distinta debe aparecer, también las de la mitad del texto. "
    "Para una búsqueda copia su tema sin añadir información. Nunca inventes la consulta. "
    "Si falta un dato indispensable o se pide una acción fuera del catálogo, devuelve pasos vacíos. "
    "Una petición sobre la portada del periódico 20 Minutos usa portada. "
    "Si se pide buscar 20 minutos en YouTube, usa youtube con consulta 20 minutos. "
    "La consulta es texto vacío para acciones que no son búsquedas. Ejemplo: "
    "«Busca piano en YouTube y comprueba la conexión» da "
    '{"pasos":[{"accion":"youtube","consulta":"piano"},{"accion":"wifi","consulta":""}]}. '
    "Herramientas: "
    + " | ".join(f"{key}: {purpose}" for key, (purpose, _, _) in TOOLS.items())
)

PLAN_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["pasos"],
    "properties": {
        "pasos": {
            "type": "array", "maxItems": 8,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["accion", "consulta"],
                "properties": {
                    "accion": {"enum": list(TOOLS)},
                    "consulta": {"type": "string", "maxLength": 180},
                },
            },
        },
    },
}


def plan_request(text):
    normalized = unicodedata.normalize("NFC", text)
    match = re.fullmatch(r"\s*(?:oye[, ]+|taller[, ]+)?prepara(?:me)?\s+(?:un\s+|el\s+)?encargo\b[\s:,.!?–-]*(.*?)\s*", normalized, re.I)
    return match[1] if match else None


def commands_from_plan(plan):
    steps = plan.get("pasos") if isinstance(plan, dict) else None
    if not isinstance(steps, list) or not 1 <= len(steps) <= 8:
        raise ValueError("Me falta una acción compatible o el tema que quieres buscar. Prueba «prepara un encargo: busca jazz en YouTube y comprueba el wifi».")
    commands = []
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"accion", "consulta"}:
            raise ValueError("El plan local generó un paso incompleto.")
        action, query = step["accion"], step["consulta"]
        if not isinstance(action, str) or action not in TOOLS or not isinstance(query, str):
            raise ValueError("El plan contiene una acción fuera del catálogo del Taller.")
        query = " ".join(query.split())
        _, template, needs_query = TOOLS[action]
        if len(query) > 180 or (needs_query and not query):
            raise ValueError("El plan necesita una consulta válida para cada búsqueda.")
        command = template.format(query)
        if command not in commands:
            commands.append(command)
    return commands


START_WORK = [TOOLS[tool][1] for tool in ("curro", "wifi", "disco", "sistema", "contenedores")]


def complete_explicit_steps(goal, commands):
    """Keep an unambiguous inventory request if the model skips a brief clause."""
    inventory = TOOLS["contenedores"][1]
    normalized = "".join(char for char in unicodedata.normalize("NFD", goal.casefold())
                         if not unicodedata.combining(char))
    if inventory in commands or re.search(r"\b(?:no|sin|evita|excepto)\b", normalized):
        return commands
    requested = re.search(r"\b(?:que contenedores tengo|lista(?:me)? (?:mis |los )?contenedores)\b", normalized)
    if not requested:
        return commands
    if len(commands) >= 8:
        raise ValueError("El plan alcanzó ocho pasos sin incluir el listado de contenedores. Divide el encargo para revisarlo completo.")
    following = normalized[requested.end():]
    for index, command in enumerate(commands):
        for prefix in ("busca en YouTube ", "busca en internet ", "busca en mis documentos "):
            if command.startswith(prefix):
                query = "".join(char for char in unicodedata.normalize("NFD", command[len(prefix):].casefold())
                                if not unicodedata.combining(char))
                if query in following:
                    return [*commands[:index], inventory, *commands[index:]]
    return [*commands, inventory]
