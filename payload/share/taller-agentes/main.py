#!/usr/bin/env python3
import argparse
import collections
import concurrent.futures
import json
import os
import queue
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import unquote

from city_core import AGENTS, HELP, command_text, fold, prepare, wifi_snapshot
from forja import CALCULATOR, FILES, PRESUPUESTO, check_source, project_path, project_request
from commands import execute, parse, parse_chain

RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
SOCKET = RUNTIME / "taller-agentes.sock"
STATUS = RUNTIME / "taller-agentes-status.json"
LIMIT = 65_536
MODEL_ROOT = Path.home() / ".local/share/taller"
sys.path.append(str(MODEL_ROOT))
from planificador import plan_request
from bridge import run as kwin_query

AGENT_EXAMPLES = {
    "forge": "Crea un proyecto llamado ",
    "web": "busca en YouTube ",
    "files": "lista carpeta ~/Documents",
    "docker": "lista mis contenedores",
    "system": "estado del wifi",
    "media": "baja el volumen",
    "research": "busca en mis documentos ",
}
AGENT_CATALOG = [
    {"key": key, "name": name, "description": description, "hue": color, "example": AGENT_EXAMPLES[key]}
    for key, (name, description, color) in AGENTS.items()
]


def place_registry():
    return kwin_query("""
const window = workspace.windowList().find(w => String(w.desktopFileName || w.resourceClass) === "taller-agentes");
const screen = workspace.screens.find(s => s.name.startsWith("HDMI-"))
    || workspace.screens.find(s => s.name === "eDP-1") || workspace.activeScreen;
if (!window || !screen) return {placed: false};
const desktop = workspace.currentDesktopForScreen(screen);
if (window.output !== screen) workspace.sendClientToScreen(window, screen);
window.desktops = [desktop];
const area = workspace.clientArea(KWin.MaximizeArea, screen, desktop);
const width = Math.min(window.width, area.width);
const height = Math.min(window.height, area.height);
area.x += Math.max(0, area.width - width - 32);
area.y += Math.max(0, Math.min(80, area.height - height));
area.width = width;
area.height = height;
window.frameGeometry = area;
return {placed: true};
""")


def client(request):
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(4)
        conn.connect(str(SOCKET))
        conn.sendall(json.dumps(request, ensure_ascii=False).encode() + b"\n")
        return json.loads(conn.makefile("rb").readline(LIMIT))


def desktop(show):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtGui import QIcon
    from PyQt6.QtNetwork import QLocalServer
    from PyQt6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel,
                                 QLineEdit, QMainWindow, QPlainTextEdit, QPushButton,
                                 QVBoxLayout, QWidget)

    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    app.setDesktopFileName("taller-agentes")
    icon = QIcon.fromTheme("taller-agentes")
    window = QMainWindow()
    window.setWindowTitle("Mesa de encargos · Registro")
    window.setWindowIcon(icon)
    window.resize(660, 540)
    body = QWidget()
    window.setCentralWidget(body)
    layout = QVBoxLayout(body)
    header = QHBoxLayout()
    title = QLabel("Mesa de encargos")
    title.setObjectName("title")
    header.addWidget(title, 1)
    for label, desktop_file in (("Voz", "taller-hablar.desktop"), ("Cuaderno", "taller-cuaderno.desktop")):
        button = QPushButton(label)
        button.clicked.connect(lambda _checked=False, app_id=desktop_file: subprocess.Popen(
            ["/usr/bin/gtk-launch", app_id], start_new_session=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        header.addWidget(button)
    layout.addLayout(header)
    grid = QGridLayout()
    layout.addLayout(grid)
    cards = {}
    for index, (agent, (name, description, color)) in enumerate(AGENTS.items()):
        tile = QFrame()
        tile.setStyleSheet(f"QFrame {{ border: 1px solid {color}; border-radius: 12px; background: #342f28; }} "
                           "QLabel { border: 0; background: transparent; }")
        tile_layout = QVBoxLayout(tile)
        heading = QLabel(name)
        heading.setStyleSheet(f"color: {color}; font-weight: bold;")
        tile.setToolTip(description)
        tile_layout.addWidget(heading)
        status = QLabel("EN ESPERA")
        status.setWordWrap(True)
        tile_layout.addWidget(status)
        cards[agent] = status
        tile.setCursor(Qt.CursorShape.PointingHandCursor)
        tile.mousePressEvent = lambda event, key=agent: seed_command(key)
        grid.addWidget(tile, index // 4, index % 4)

    layout.addWidget(QLabel("Registro de actividad"))
    log = QPlainTextEdit()
    log.setReadOnly(True)
    log.document().setMaximumBlockCount(300)
    layout.addWidget(log, 1)
    entry = QLineEdit()
    entry.setPlaceholderText("Escribe una orden o «ayuda» · Intro")
    toolbar = QHBoxLayout()
    toolbar.addWidget(entry, 1)
    send = QPushButton("Enviar")
    toolbar.addWidget(send)
    layout.addLayout(toolbar)
    window.setStyleSheet("""
        QWidget {background:#292821;color:#f2e7cf;font-size:13px}
        QLabel#title {font:bold 24px "DejaVu Serif";color:#f0d7ae;padding:6px}
        QPlainTextEdit,QLineEdit {background:#2d2c24;border:1px solid #726552;border-radius:8px;padding:8px}
        QPushButton {background:#48392c;color:#f2d9b8;border:1px solid #ba8764;border-radius:8px;padding:8px}
    """)
    trail = collections.deque(maxlen=50)
    pool = {agent: concurrent.futures.ThreadPoolExecutor(max_workers=1) for agent in AGENTS}
    observe_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    actions = {}
    approvals = {}
    chain_messages = queue.SimpleQueue()
    completed = collections.OrderedDict()
    chain_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    model_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    last_agent = ""
    last_state = ""
    next_id = 0
    last_wifi = ""
    known_inbox = None
    observation = None
    published = None

    def seed_command(agent):
        entry.setText(AGENT_EXAMPLES[agent])
        entry.setFocus()
        entry.end(False)

    def align_window():
        if window.isVisible():
            try:
                place_registry()
            except (RuntimeError, OSError):
                pass

    def show_window():
        window.showNormal()
        window.raise_()
        window.activateWindow()
        entry.setFocus()
        QTimer.singleShot(100, align_window)

    def event(agent, message):
        nonlocal last_agent, last_state
        if agent in AGENTS:
            last_agent = AGENTS[agent][0]
            last_state = "error" if "INCIDENCIA" in message else "waiting" if "permiso" in message else "work"
        source = AGENTS[agent][0] if agent in AGENTS else agent
        entry_text = f"{time.strftime('%H:%M:%S')}  {source}  {message}"
        trail.append(entry_text)
        log.appendPlainText(entry_text)

    def publish():
        nonlocal published
        state = {"_agents": AGENT_CATALOG}
        for agent, card in cards.items():
            active = [(number, future.running()) for number, (owner, _, future) in actions.items() if owner == agent]
            waiting = [number for number, jobs in approvals.items() if any(job[0] == agent for job in jobs)]
            count = len(active) + len(waiting)
            pieces = [f"↻ EN CURSO #{number}" if running else f"… EN COLA #{number}" for number, running in active]
            pieces.extend(f"◇ CONFIRMACIÓN #{number}" for number in waiting)
            if not pieces:
                pieces.append("◌ EN ESPERA" + (f" · {last_wifi}" if agent == "system" and last_wifi else ""))
            card.setText("   ".join(pieces[:4]))
            state[agent] = count
            state.setdefault("_labels", {})[agent] = card.text()
        state["_last"] = trail[-1][:550] if trail else ""
        state["_mascota"] = {"agent": last_agent, "state": last_state}
        if state != published:
            temporary = STATUS.with_suffix(".tmp")
            temporary.write_text(json.dumps(state), encoding="utf-8")
            temporary.replace(STATUS)
            published = state

    def launch_job(number, job):
        agent, action, args, _, _ = job
        future = pool[agent].submit(execute, job)
        actions[number] = agent, action, future
        event(agent, f"#{number} · {action} · solicitud en cola")

    def launch_chain(number, jobs):
        def work():
            lines = []
            for index, job in enumerate(jobs, 1):
                agent, action = job[:2]
                chain_messages.put((number, agent, f"paso {index}/{len(jobs)} · {action}"))
                try:
                    output = execute(job)
                except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                    prior = "\n\n".join(lines)
                    failure = f"Paso {index} de {len(jobs)} · {AGENTS[agent][0]} · {error}. Los pasos posteriores quedaron pendientes."
                    raise RuntimeError(f"{prior}\n\n{failure}" if prior else failure) from error
                chain_messages.put((number, agent, f"paso {index} terminado · {output[:450]}"))
                lines.append(f"{index}. {AGENTS[agent][0]}\n{output[:950]}")
            return "\n\n".join(lines)

        actions[number] = jobs[0][0], "cadena", chain_pool.submit(work)

    def new_chain(jobs, force_review=False):
        nonlocal next_id
        if len(actions) + len(approvals) >= 20:
            return "La cola está llena."
        next_id += 1
        number = next_id
        if force_review or any(job[3] for job in jobs):
            return review(number, jobs)
        launch_chain(number, jobs)
        return f"Cadena {number} en marcha · {len(jobs)} pasos."

    def review(number, jobs):
        approvals[number] = jobs
        ops = "\n".join(
            f"{index}. FORJA · Crear y probar {job[2][0]}/{FILES[job[2][2]]}"
            if job[1] == "taller_project"
            else f"{index}. {AGENTS[job[0]][0]} · {job[1]} {' → '.join(job[2])}".rstrip()
            for index, job in enumerate(jobs, 1))
        event(jobs[0][0], f"#{number} espera permiso: {ops}")
        return f"Confirma o cancela la tarea {number}.\n{ops}"

    def plan_jobs(commands):
        if not isinstance(commands, list) or not 1 <= len(commands) <= 8 or any(
                not isinstance(text, str) or not 1 <= len(text) <= 500 for text in commands):
            raise ValueError("El plan no está en el formato admitido.")
        specs = [parse(command) for command in commands]
        if any(spec is None for spec in specs):
            raise ValueError("El plan propone una acción que la ciudad no sabe ejecutar.")
        return tuple(prepare(spec) for spec in specs)

    def project_jobs(project):
        if not isinstance(project, dict) or set(project) - {"name", "source", "kind", "inputs"}:
            raise ValueError("Formato de proyecto inválido.")
        name, kind = project["name"], project["kind"]
        if not isinstance(kind, str) or kind not in FILES:
            raise ValueError("Ese tipo de proyecto no está disponible.")
        source = check_source(project["source"], kind)
        if (kind == "calculadora" and source != CALCULATOR) or (kind == "presupuesto" and source != PRESUPUESTO):
            raise ValueError("La plantilla del proyecto no coincide.")
        inputs = project.get("inputs", ())
        if not isinstance(inputs, (tuple, list)) or len(inputs) > 6 or any(not isinstance(path, str) for path in inputs) or (inputs and kind != "presupuesto"):
            raise ValueError("Archivos de entrada inválidos.")
        path = project_path(name)
        if path.exists() or path.is_symlink():
            raise ValueError(f"Ya existe {path.name}. Elige otro nombre.")
        return (("forge", "taller_project", (path.name, source, kind, tuple(inputs)), True, ()),)

    def prepare_request(project, goal):
        nonlocal next_id
        if len(actions) + len(approvals) >= 20:
            return "La cola está llena."
        owner = "forge" if project else "system"
        def work():
            from assistant import Engine, Signals
            engine = Engine(Signals())
            try:
                if project:
                    source, kind = engine.project_code(project)
                    jobs = project_jobs({"name": project.name, "kind": kind, "source": source, "inputs": project.inputs})
                    files = "\n".join(f"Entrada: {path}" for path in project.inputs)
                    return jobs, f"{files}\n\n{FILES[kind]}\n{source}".lstrip()
                return plan_jobs(engine.plan(goal)), ""
            finally:
                engine.terminate(engine.server)

        next_id += 1
        number = next_id
        actions[number] = owner, "preparar", model_pool.submit(work)
        event(owner, f"#{number} · preparando propuesta")
        return f"Tarea {number} · preparando propuesta."

    def dispatch(text, context=""):
        nonlocal next_id
        text = command_text(text).removeprefix("/ciudad ").strip()
        plain = fold(text)
        if plain in ("", "/ciudad", "ciudad", "abre el taller", "abre taller", "panel de agentes"):
            show_window()
            return "Taller de agentes abierto."
        if plain.rstrip("?.") in ("ayuda", "ayuda ciudad", "ayuda agentes"):
            help_text = HELP + ("\n«Guarda esta mesa como edición», «recupera la mesa edición» o "
                                "«mueve esta ventana al HDMI» desde Voz del Taller.")
            event("Taller", help_text)
            return help_text
        if plain in ("estado de agentes", "quien esta trabajando", "quien trabaja"):
            return "; ".join(f"{AGENTS[key][0]}: {card.text()}" for key, card in cards.items())
        if plain in ("ultimo resultado", "que hicieron los agentes"):
            return trail[-1] if trail else "Todavía no hay actividad."
        generic = re.fullmatch(r"(confirm[ao]|autoriz[ao]|cancel[ao]) (?:el |este |ese )?encargo[.!]?", plain)
        if generic:
            if len(approvals) != 1:
                return "Indica el número del encargo que quieres confirmar o cancelar."
            plain = f"{generic[1]} tarea {next(iter(approvals))}"
        elif len(approvals) == 1 and re.fullmatch(r"(?:si(?:[ ,.!]+si)?|dale|adelante)[.!]?", plain):
            plain = f"confirma tarea {next(iter(approvals))}"
        decision = re.fullmatch(r"(confirma|confirmo|autoriza|autorizo|cancela|cancelo) (?:(?:la )?tarea )?#?(\d+)[.!]?", plain)
        if decision:
            number = int(decision[2])
            jobs = approvals.pop(number, None)
            if jobs is None:
                active = actions.get(number)
                if decision[1].startswith("cancel") and active and active[2].cancel():
                    event(active[0], f"#{number} · cancelada antes de ejecutar")
                    return f"Tarea {number} cancelada."
                return f"La tarea {number} no está pendiente de autorización."
            if decision[1].startswith("cancel"):
                completed.pop(number, None)
                event("Taller", f"#{number} · cancelada")
                return f"Tarea {number} cancelada."
            completed.pop(number, None)
            if len(jobs) == 1:
                launch_job(number, jobs[0])
            else:
                launch_chain(number, jobs)
            return f"Tarea {number} autorizada."
        project = project_request(text)
        goal = plan_request(text)
        if project or goal is not None:
            return prepare_request(project, goal)
        batch = parse_chain(text, context)
        if batch:
            return new_chain(tuple(prepare(spec) for spec in batch))
        raw = parse(text, context=context)
        if not raw:
            return None
        if len(actions) + len(approvals) >= 20:
            return "La cola está llena. Espera o cancela una tarea pendiente."
        job = prepare(raw)
        next_id += 1
        agent, action, args, confirmation, _ = job
        event(agent, f"#{next_id} · {text[:250]}")
        if confirmation:
            approvals[next_id] = (job,)
            details = ("apagar el Wi-Fi" if action == "radio" else
                       " → ".join(args if action == "move" else args[:1]))
            event(agent, f"#{next_id} espera permiso: {action} {details}")
            return f"Confirma o cancela la tarea {next_id}. {action}: {details}."
        launch_job(next_id, job)
        return f"{AGENTS[agent][0]} recibió la tarea {next_id}."

    def safe_dispatch(text, context=""):
        try:
            return dispatch(text, context)
        except (OSError, ValueError, RuntimeError) as error:
            event("Taller", str(error))
            return str(error)

    def keyboard():
        text = entry.text()
        entry.clear()
        reply = safe_dispatch(text)
        if reply is None:
            event("Taller", "Orden no reconocida. Escribe «ayuda».")
        else:
            log.appendPlainText(reply)

    def poll():
        nonlocal observation, last_wifi
        while not chain_messages.empty():
            number, agent, line = chain_messages.get_nowait()
            if number in actions:
                _, action, future = actions[number]
                actions[number] = (agent, action, future)
            event(agent, f"#{number} · {line}")
        for number, (agent, action, future) in list(actions.items()):
            if not future.done():
                continue
            del actions[number]
            if future.cancelled():
                continue
            try:
                output = future.result()
                if action == "preparar":
                    jobs, source = output
                    summary = review(number, jobs)
                    completed[number] = {"done": True, "message": summary, "preview": source,
                                         "approval": number}
                    if source:
                        log.appendPlainText(source)
                    while len(completed) > 35:
                        completed.popitem(last=False)
                    continue
                output = output[:10000]
                completed[number] = {"done": True, "message": output}
                event(agent, f"#{number} · {action} · {output[:2000]}")
            except Exception as error:
                completed[number] = {"done": True, "message": str(error), "error": True}
                event(agent, f"#{number} · INCIDENCIA · {error}")
            while len(completed) > 35:
                completed.popitem(last=False)
        if observation and observation.done():
            try:
                wifi = observation.result()
                if wifi != last_wifi:
                    event("system", "Estado Wi-Fi: " + wifi)
                    last_wifi = wifi
            except (OSError, RuntimeError, TimeoutError):
                pass
            observation = None
        publish()

    def observe():
        nonlocal observation, known_inbox
        if observation is None:
            observation = observe_pool.submit(wifi_snapshot)
        inbox = Path.home() / "Documents/Taller/Entrada"
        try:
            current = frozenset(path.name for path in inbox.iterdir()
                                if not path.name.startswith(".") and path.is_file() and not path.is_symlink())
        except OSError:
            return
        if known_inbox is not None and current - known_inbox:
            entries = ", ".join(sorted(current - known_inbox)[:4])
            event("files", "Nuevas entradas: " + entries + ". Di «procesa la bandeja» para iniciar.")
        known_inbox = current

    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    QLocalServer.removeServer(str(SOCKET))
    if not server.listen(str(SOCKET)):
        raise RuntimeError(server.errorString())

    def receive():
        conn = server.nextPendingConnection()

        def finish():
            if conn.bytesAvailable() > LIMIT:
                conn.abort()
            elif conn.canReadLine():
                try:
                    request = json.loads(bytes(conn.readLine(LIMIT)))
                    if "task" in request:
                        task = request["task"]
                        status = completed.get(task, {"done": task not in actions,
                                                       "message": "En curso." if task in actions else "Tarea no disponible."})
                        conn.write(json.dumps(status, ensure_ascii=False).encode() + b"\n")
                        conn.disconnectFromServer()
                        return
                    if "project" in request:
                        result = new_chain(project_jobs(request["project"]), force_review=True)
                    elif "plan" in request:
                        result = new_chain(plan_jobs(request["plan"]), force_review=True)
                    else:
                        text = request["text"]
                        if not isinstance(text, str) or len(text) > 4000:
                            raise ValueError("Solicitud no válida.")
                        context = request.get("window", "")
                        if context != "no-context" and not re.fullmatch(r"\{?[0-9a-fA-F-]{36}\}?", str(context)):
                            context = ""
                        result = safe_dispatch(text, context)
                    publish()
                    reply = {"handled": result is not None, "message": result or ""}
                except (KeyError, OSError, ValueError, RuntimeError, TypeError) as error:
                    reply = {"handled": True, "message": str(error) or "Solicitud no válida."}
                conn.write(json.dumps(reply, ensure_ascii=False).encode() + b"\n")
                conn.disconnectFromServer()

        conn.readyRead.connect(finish)
        conn.disconnected.connect(conn.deleteLater)
        finish()

    server.newConnection.connect(receive)
    entry.returnPressed.connect(keyboard)
    send.clicked.connect(keyboard)
    pulse = QTimer(app)
    pulse.timeout.connect(poll)
    pulse.start(750)
    watch = QTimer(app)
    watch.timeout.connect(observe)
    watch.start(15000)
    event("Taller", "Taller listo. Escribe «ayuda» para ver los encargos.")
    observe()
    if show:
        show_window()
    return app.exec()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--align-registry", action="store_true")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--submit")
    parser.add_argument("--plan")
    parser.add_argument("--widget")
    args = parser.parse_args()
    if args.align_registry:
        place_registry()
        return 0
    if args.serve:
        os.umask(0o077)
        return desktop(False)
    if args.plan is not None:
        print(json.dumps(client({"plan": json.loads(args.plan)}), ensure_ascii=False))
        return 0
    if args.widget is not None:
        command = unquote(args.widget).strip()[:1000]
        try:
            result = client({"text": command})
        except (OSError, ValueError):
            print("Taller no está disponible.")
            return 1
        print(result["message"] or "Orden no reconocida. Escribe «ayuda».")
        return 0
    if args.submit is None:
        subprocess.run(["systemctl", "--user", "start", "taller-agentes.service"], check=True, timeout=5)
        for _ in range(25):
            try:
                client({"text": "abre el taller"})
                return 0
            except (OSError, ValueError):
                time.sleep(0.1)
        return 1
    print(json.dumps(client({"text": args.submit}), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
