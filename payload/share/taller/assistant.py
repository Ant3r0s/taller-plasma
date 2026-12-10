#!/usr/bin/env python3
"""On-demand desktop voice companion, with ephemeral conversations and cancellable streaming."""
import argparse
from array import array
import json
import os
import queue
import re
import secrets
import select
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import wave
import unicodedata
from pathlib import Path

from PyQt6.QtCore import QObject, QRect, QSettings, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel,
                             QFileDialog, QLineEdit, QMainWindow, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from planificador import PLAN_PROMPT, PLAN_SCHEMA, START_WORK, commands_from_plan, complete_explicit_steps, plan_request
from forja import CALCULATOR, PRESUPUESTO, check_source, project_request

HOME = Path.home()
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
ASSETS = HOME / ".local/share/taller-modelos"
SOCKET = RUNTIME / "taller-agentes.sock"
VOICE_SOCKET = RUNTIME / "taller-voz.sock"
PIPER = ASSETS / "venv/bin/piper"
MODELS = {
    "gemma4e2": ("Gemma 4 E2B", "gemma-4-E2B-it-Q4_0.gguf", 3100),
    "qwen2": ("Qwen 2B · Rápido", "Qwen3.5-2B-Q4_K_M.gguf", 1400),
    "qwen4": ("Qwen 4B · Análisis", "Qwen3.5-4B-Q4_K_M.gguf", 3750),
}
VOICES = {
    "cobre": ("Cobre · Grave", "es_ES-sharvard-medium.onnx", "0", "1.06"),
    "arcilla": ("Arcilla · Serena", "es_ES-sharvard-medium.onnx", "1", "1.03"),
    "original": ("Voz anterior", "es_ES-davefx-medium.onnx", "0", "1.0"),
}
GREETING = "El Taller está en marcha. Dime qué necesitas y nos ponemos manos a la obra."
IDENTITY = (
    "Soy la Voz del Taller. Puedes conversar conmigo por escrito o por voz "
    "y encargarme cosas en este ordenador. La Mesa de encargos es el tablero donde ves "
    "qué agente trabaja y el resultado de cada tarea."
)
CAPABILITIES = (
    "Puedo abrir Chrome, buscar en YouTube o en la web, leer documentos de las carpetas "
    "configuradas, consultar el Wi-Fi o el disco, controlar la reproducción, gestionar "
    "contenedores y mover ventanas o recuperar mesas. Algunas acciones requieren tu "
    "confirmación. Di «prepara un encargo» y tu objetivo para que convierta la petición "
    "en pasos que puedes revisar en la Mesa."
)
PROMPT = (
    f"{IDENTITY} {CAPABILITIES} Responde en español claro y breve. "
    "Al presentarte, usa el nombre Voz del Taller. Describe solo las funciones indicadas. "
    "Las órdenes reconocidas se ejecutan mediante los agentes del Taller. "
    "Jamás simules que preparaste o ejecutaste un encargo. Si no reconoces una petición de trabajo, "
    "explica cómo pedirla a Forja o con «prepara un encargo». Evita Markdown en las respuestas habladas. "
    "Si te preguntan por imágenes, menciona que esta ventana recibe texto y voz."
)


def describe_taller(text, model):
    plain = "".join(char for char in unicodedata.normalize("NFD", text.casefold())
                    if not unicodedata.combining(char))
    plain = " ".join(re.sub(r"[¿?¡!,.;:]", " ", plain).split())
    plain = re.sub(r"^(?:(?:oye|taller) |(?:me )?puedes decir |(?:me )?podrias decir |dime )+", "", plain)
    if re.fullmatch(r"(?:que|cual es el) modelo (?:eres|usas|utilizas|hay|estas usando)", plain):
        return f"Para esta conversación tienes seleccionado {MODELS[model][0]}. Los encargos pasan por los agentes del Taller."
    identity = r"(?:quien eres|que eres|como te llamas|que es la voz del taller)"
    abilities = (r"(?:de que eres capaz|que (?:sabes|puedes) hacer|que puedes hacer por mi|"
                 r"cuales son tus (?:funciones|poderes|herramientas)|que poderes tiene (?:el )?taller|"
                 r"que puede hacer (?:el )?taller|que herramientas tienes|tienes herramientas|"
                 r"que diferencia hay entre (?:tu|la voz) y la mesa de encargos)")
    if re.fullmatch(rf"(?:{identity}|{abilities})(?: y (?:{identity}|{abilities}))?", plain):
        return f"{IDENTITY} {CAPABILITIES}"
    return None


def send_agent(payload):
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(4)
        conn.connect(str(SOCKET))
        conn.sendall(json.dumps(payload, ensure_ascii=False).encode() + b"\n")
        return json.loads(conn.makefile("rb").readline(65536))


def plan_decision(text, pending):
    plain = " ".join(re.sub(r"[¿?¡!,.;:]", " ", text.casefold()).split())
    if pending and re.fullmatch(r"(?:sí|si)(?: (?:sí|si))?", plain):
        return "confirma"
    decision = re.fullmatch(r"(?:sí |si )?(confirma|confirmo|autorizo|autoriza|cancela|cancelo|adelante|dale|hazlo)(?: (?:el |este |ese )?encargo)?", plain)
    if not decision or (not pending and "encargo" not in plain.split()):
        return None
    return "cancela" if decision[1].startswith("cancel") else "confirma"


def spoken_text(text):
    text = re.sub(r"```.*?(?:```|$)", " ", text, flags=re.S)
    text = re.sub(r"!?\[([^]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s*(?:#{1,6}\s+|[-+]\s+|>\s*)", "", text, flags=re.M)
    text = re.sub(r"(?<=\d)\s*\*\s*(?=\d)", " por ", text)
    text = re.sub(r"[\x60*~_]", "", text)
    return " ".join(text.split())


def active_context():
    explicit = os.environ.get("TALLER_WINDOW_ID")
    if explicit:
        return explicit
    try:
        from mesas import context
        return context() or "no-context"
    except Exception:
        return "no-context"


def available_mib():
    line = next(line for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemAvailable:"))
    return int(line.split()[1]) // 1024


class Cancelled(Exception):
    pass


class Signals(QObject):
    status = pyqtSignal(str)
    transcript = pyqtSignal(str)
    piece = pyqtSignal(str)
    finished = pyqtSignal()
    error = pyqtSignal(str)


class Engine:
    def __init__(self, signals):
        self.signals = signals
        self.pending_plan = None
        self.stop_event = threading.Event()
        self.processes = set()
        self.lock = threading.Lock()
        self.history = []
        self.server = None
        self.size = None
        self.port = None
        self.key = secrets.token_hex(18)
        self.speech = queue.Queue()

    def check(self):
        if self.stop_event.is_set():
            raise Cancelled

    @staticmethod
    def terminate(process):
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def interrupt(self, unload=False):
        self.stop_event.set()
        with self.lock:
            for process in tuple(self.processes):
                if process.poll() is None:
                    process.terminate()
            if unload and self.server and self.server.poll() is None:
                self.server.terminate()

    def start(self, command, **kwargs):
        self.check()
        process = subprocess.Popen(command, stderr=subprocess.DEVNULL, **kwargs)
        with self.lock:
            self.processes.add(process)
            if self.stop_event.is_set():
                process.terminate()
        return process

    def forget_process(self, process):
        self.terminate(process)
        with self.lock:
            self.processes.discard(process)

    def capture(self):
        self.signals.status.emit("Escuchando… Habla y haz una pausa.")
        proc = self.start(["pw-record", "--raw", "--rate", "16000", "--channels", "1",
                           "--format", "s16", "-"], stdout=subprocess.PIPE)
        try:
            frame = 640
            pending = bytearray()
            preroll = bytearray()
            speech = bytearray()
            voiced = 0
            quiet = 0
            heard = False
            until = time.monotonic() + 16
            while time.monotonic() < until:
                self.check()
                if not select.select([proc.stdout], [], [], 0.10)[0]:
                    continue
                piece = os.read(proc.stdout.fileno(), 4096)
                if not piece:
                    break
                pending.extend(piece)
                while len(pending) >= frame:
                    chunk = pending[:frame]
                    del pending[:frame]
                    loud = sum(sample * sample for sample in array("h", chunk)) >= 300 * 300 * (frame // 2)
                    if not heard:
                        preroll.extend(chunk)
                        del preroll[:-frame * 16]
                        voiced = voiced + 1 if loud else max(0, voiced - 1)
                        if voiced >= 4:
                            heard = True
                            speech.extend(preroll)
                    else:
                        speech.extend(chunk)
                        quiet = 0 if loud else quiet + 1
                        if quiet >= 45:
                            return bytes(speech)
            return bytes(speech)
        finally:
            self.forget_process(proc)

    def transcribe(self):
        pcm = self.capture()
        self.check()
        if len(pcm) < 8000:
            raise ValueError("No detecté voz. Prueba acercándote al micrófono.")
        self.signals.status.emit("Pasando voz a texto…")
        with tempfile.TemporaryDirectory(prefix="taller-voz-", dir=RUNTIME) as directory:
            filename = Path(directory) / "orden.wav"
            with wave.open(str(filename), "wb") as track:
                track.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                track.writeframes(pcm)
            proc = self.start([os.environ.get("TALLER_WHISPER", "whisper-cli"), "-m", str(ASSETS / "models/ggml-small.bin"),
                               "-f", str(filename), "-l", "es", "-t", "4", "-nt", "-np",
                               "--prompt", "Taller, Chrome, YouTube, Docker, escritorio, Curro, Sofá."],
                              stdout=subprocess.PIPE)
            try:
                raw, _ = proc.communicate(timeout=80)
                self.check()
                if proc.returncode:
                    raise RuntimeError("Whisper no pudo transcribir el audio.")
            finally:
                self.forget_process(proc)
        text = re.sub(r"^\[[^]]+\]\s*", "", raw.decode(errors="replace").strip())
        if not text:
            raise ValueError("La transcripción está vacía.")
        return text

    def load_model(self, size):
        if self.server and self.server.poll() is None and size == self.size:
            return
        self.terminate(self.server)
        name, filename, needed = MODELS[size]
        free = available_mib()
        if free < needed:
            raise RuntimeError(f"Hay {free} MiB de RAM disponibles. Las órdenes siguen funcionando. "
                               "Para conversar, prueba Rápido o cierra alguna aplicación.")
        with socket.socket(socket.AF_INET) as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]
        model = ASSETS / "models" / filename
        if not model.is_file():
            raise ValueError("Instala los modelos locales con tools/install-models.sh.")
        self.signals.status.emit(f"Cargando {name}…")
        gemma = size == "gemma4e2"
        binary = [os.environ.get("TALLER_LLAMA", "llama-server")]
        args = [*binary, "-m", str(model), "--host", "127.0.0.1", "--port", str(self.port),
                "--api-key", self.key, "-ngl", "0", "-c", "4096" if gemma else "3072",
                "-np", "1", "-t", "4", "-ctk", "q8_0", "-ctv", "q8_0", "--reasoning", "off",
                "--sleep-idle-seconds", "45"]
        environment = None
        if gemma:
            args += ["--device", "none", "--no-op-offload", "--no-repack",
                     "--fit", "off", "--lazy-mode", "on", "-b", "192", "-ub", "128"]
            environment = {**os.environ, "ROCR_VISIBLE_DEVICES": "", "HIP_VISIBLE_DEVICES": ""}
        self.server = subprocess.Popen(args, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.size = size
        deadline = time.monotonic() + 80
        while time.monotonic() < deadline:
            self.check()
            if self.server.poll() is not None:
                raise RuntimeError("El motor local no pudo cargar el modelo.")
            try:
                health = urllib.request.Request(f"http://127.0.0.1:{self.port}/health",
                                                headers={"Authorization": f"Bearer {self.key}"})
                with urllib.request.urlopen(health, timeout=1) as response:
                    if response.status == 200:
                        return
            except (OSError, urllib.error.URLError):
                self.stop_event.wait(.3)
        raise RuntimeError("El modelo tardó demasiado en responder.")

    def request(self, parameters):
        return urllib.request.Request(
            f"http://127.0.0.1:{self.port}/v1/chat/completions",
            data=json.dumps(parameters).encode(),
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
        )

    def answer(self, text, size):
        self.load_model(size)
        self.signals.status.emit(f"Generando en local · {MODELS[size][0]}")
        history_limit = 4 if size == "gemma4e2" else 6
        requested = [{"role": "system", "content": PROMPT}, *self.history[-history_limit:], {"role": "user", "content": text}]
        chunks = []
        for attempt in range(2):
            reason = None
            request = self.request({"messages": requested, "stream": True, "max_tokens": 520, "temperature": 0.45})
            with urllib.request.urlopen(request, timeout=100) as response:
                for line in response:
                    self.check()
                    if not line.startswith(b"data:") or b"[DONE]" in line:
                        continue
                    choices = json.loads(line[5:]).get("choices", [])
                    if choices:
                        reason = choices[0].get("finish_reason") or reason
                        piece = choices[0].get("delta", {}).get("content")
                        if piece:
                            chunks.append(piece)
                            yield piece
            if reason != "length":
                return
            if attempt == 0:
                requested.extend([{"role": "assistant", "content": "".join(chunks)},
                                  {"role": "user", "content": "Continúa exactamente donde se cortó, sin repetir."}])
        yield "\n\nLa respuesta alcanzó el límite de esta conversación."

    def plan(self, goal):
        if not goal or len(goal) > 720:
            raise ValueError("Describe qué quieres conseguir en una o dos frases tras «prepara un encargo».")
        if goal.strip(" .!?").casefold() in {"puesta a punto", "puesta a punto del taller", "prepara mi jornada"}:
            return START_WORK
        model = "gemma4e2"
        running_gemma = self.size == model and self.server and self.server.poll() is None
        if not running_gemma and available_mib() < MODELS[model][2] and (ASSETS / "models" / MODELS["qwen2"][1]).is_file():
            model = "qwen2"
        self.load_model(model)
        self.signals.status.emit(f"Preparando los pasos · {MODELS[model][0]}")
        request = self.request({
            "messages": [{"role": "system", "content": PLAN_PROMPT}, {"role": "user", "content": goal}],
            "max_tokens": 450, "temperature": 0,
            "response_format": {"type": "json_schema", "json_schema": {"name": "encargo", "schema": PLAN_SCHEMA}},
        })
        with urllib.request.urlopen(request, timeout=100) as response:
            result = json.load(response)["choices"][0]["message"]["content"]
        self.check()
        return complete_explicit_steps(goal, commands_from_plan(json.loads(result)))

    def project_code(self, project):
        goal, language = project.goal, project.language
        if (language == "python" and re.search(r"\bcalculadora\b", goal, re.I)
                and not re.search(r"\b(?:cient[íi]fica|gr[áa]fica|historial)\b", goal, re.I)):
            return CALCULATOR, "calculadora"
        if language == "python" and re.search(r"\b(?:presupuestos?|proveedores?)\b", goal, re.I) and (
                project.inputs or re.search(r"\bcompar", goal, re.I)):
            return PRESUPUESTO, "presupuesto"
        size = "gemma4e2"
        if self.size != size and available_mib() < MODELS[size][2] and (ASSETS / "models" / MODELS["qwen2"][1]).is_file():
            size = "qwen2"
        self.load_model(size)
        self.signals.status.emit("Forja está preparando el script…")
        instructions = (
            f"Escribe un script completo de consola en {language}, de hasta 85 líneas, usando cálculo, "
            "texto y biblioteca estándar. Al ejecutarlo sin argumentos muestra una demostración y "
            "termina. No uses input, archivos, red, terminal, módulos externos ni interfaz gráfica. "
            "Devuelve solo el código. Ejecútalo mentalmente y acaba todas las funciones y llaves."
        )
        for attempt in range(2):
            request = self.request({
                "messages": [{"role": "system", "content": instructions + (" Usa máximo 45 líneas." if attempt else "")},
                             {"role": "user", "content": goal[:1400]}],
                "max_tokens": 1600, "temperature": 0.1,
            })
            with urllib.request.urlopen(request, timeout=125) as response:
                result = json.load(response)["choices"][0]
            self.check()
            if result.get("finish_reason") == "length":
                continue
            source = (result.get("message", {}).get("content") or "").strip()
            fenced = re.fullmatch(r"```(?:python|py|javascript|js|lua)?\s*\n(.*?)\n```", source, re.I | re.S)
            try:
                return check_source(fenced[1] if fenced else source, language), language
            except ValueError:
                if attempt:
                    raise
        raise ValueError("El script quedó incompleto. Pide una versión más acotada para generar y probar el código entero.")

    def speak_loop(self, voice):
        _, filename, speaker, speed = VOICES[voice]
        model = ASSETS / "voices" / filename
        while True:
            text = self.speech.get()
            if text is None:
                return
            text = spoken_text(text)
            if not text:
                continue
            if self.stop_event.is_set():
                continue
            with tempfile.TemporaryDirectory(prefix="taller-piper-", dir=RUNTIME) as directory:
                output = Path(directory) / "speech.wav"
                proc = None
                try:
                    proc = self.start([str(PIPER), "-m", str(model), "-s", speaker, "--length-scale", speed, "-f", str(output)],
                                      stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
                    proc.communicate(input=text.encode(), timeout=14)
                    self.forget_process(proc)
                    proc = None
                    if output.exists():
                        proc = self.start(["pw-play", str(output)], stdout=subprocess.DEVNULL)
                        proc.wait(timeout=35)
                except (Cancelled, OSError, subprocess.SubprocessError):
                    pass
                finally:
                    if proc:
                        self.forget_process(proc)

    def preview_voice(self, voice):
        self.speech = queue.Queue()
        self.speech.put(GREETING)
        self.speech.put(None)
        try:
            self.speak_loop(voice)
        finally:
            self.signals.finished.emit()

    def process(self, text, size, speak, window, voice):
        self.speech = queue.Queue()
        speaker = threading.Thread(target=self.speak_loop, args=(voice,), daemon=True)
        speaker.start()
        buffered = ""
        markdown = ""
        code_block = False
        whole = []

        def display(piece):
            nonlocal buffered, markdown, code_block
            self.check()
            whole.append(piece)
            self.signals.piece.emit(piece)
            if speak:
                markdown += piece
                while "```" in markdown:
                    before, markdown = markdown.split("```", 1)
                    if not code_block:
                        buffered += before
                    code_block = not code_block
                safe = markdown.rstrip("`")
                if not code_block:
                    buffered += safe
                markdown = markdown[len(safe):]
                if re.search(r"[.!?;]\s*$", buffered) and len(buffered) >= 24:
                    self.speech.put(buffered.strip())
                    buffered = ""
                elif len(buffered) >= 150:
                    boundary = buffered.rfind(" ", 0, 150)
                    if boundary > 20:
                        self.speech.put(buffered[:boundary].strip())
                        buffered = buffered[boundary:].lstrip()

        try:
            if text is None:
                text = self.transcribe()
            self.signals.transcript.emit(text)
            description = describe_taller(text, size)
            if description:
                self.signals.piece.emit(description)
                if speak:
                    self.speech.put(description)
                self.history.extend([{"role": "user", "content": text},
                                     {"role": "assistant", "content": description}])
                self.history[:] = self.history[-8:]
                return
            if project_request(text) or plan_request(text) is not None:
                self.terminate(self.server)
            decision = plan_decision(text, self.pending_plan)
            if decision:
                if not self.pending_plan:
                    raise ValueError("En esta conversación no hay un encargo preparado. En la Mesa puedes revisar las tareas por número.")
                text = f"{decision} tarea {self.pending_plan}"
            api = send_agent({"text": text, "window": window})
            if decision or re.fullmatch(r"(?:confirma|confirmo|autorizo|autoriza|cancela|cancelo) (?:(?:la )?tarea )?#?"
                                       + re.escape(self.pending_plan or "") + r"[.!?]?", text.casefold()):
                self.pending_plan = None
            if api["handled"]:
                reply = api["message"]
                self.signals.piece.emit(reply)
                approval = re.match(r"Confirma o cancela la tarea (\d+)\.", reply)
                if approval:
                    self.pending_plan = approval[1]
                task_label = re.match(r"(?:(?:\w+ )?recibió la tarea|Cadena|Tarea)\s+(\d+)", reply)
                waiting = bool(task_label) and "cancelada" not in reply
                if speak:
                    if waiting:
                        self.speech.put("Encargo en marcha.")
                    elif reply:
                        self.speech.put(reply[:420])
                if waiting:
                    self.signals.status.emit("En espera del resultado del agente…")
                    for _ in range(490):
                        self.check()
                        result = send_agent({"task": int(task_label[1])})
                        if result["done"]:
                            message = result.get("message", "")
                            if result.get("approval"):
                                self.pending_plan = str(result["approval"])
                            if result.get("preview"):
                                self.signals.piece.emit("\n" + message + "\n\n" + result["preview"])
                            else:
                                self.signals.piece.emit("\n" + message)
                            if speak and message:
                                if result.get("approval"):
                                    steps = ". ".join(message.splitlines()[1:])
                                    self.speech.put(f"Propuesta para revisar. {steps}. Di «confirmo el encargo» o «cancelo el encargo».")
                                else:
                                    self.speech.put(message[:600] if len(message) < 650 else
                                                    "Encargo terminado. El resultado completo está en pantalla.")
                            break
                        self.stop_event.wait(.45)
                return
            for piece in self.answer(text, size):
                display(piece)
            if speak and buffered.strip():
                self.speech.put(buffered.strip())
            if whole:
                self.history.extend([{"role": "user", "content": text},
                                     {"role": "assistant", "content": "".join(whole)}])
                self.history[:] = self.history[-8:]
        except Cancelled:
            pass
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            if not self.stop_event.is_set():
                self.signals.error.emit(str(error))
                if speak and isinstance(error, ValueError):
                    self.speech.put(str(error))
        finally:
            self.speech.put(None)
            speaker.join()
            self.signals.finished.emit()


class Chat(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("chatBackground")
        self.rows = QVBoxLayout(body)
        self.rows.setContentsMargins(12, 12, 12, 12)
        self.rows.setSpacing(9)
        self.rows.addStretch()
        self.setWidget(body)
        self.messages = []
        self.reply = None

    def to_bottom(self):
        scrollbar = self.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for _, label in self.messages:
            self.size_bubble(label)

    def size_bubble(self, label):
        metrics = label.fontMetrics()
        widest = max((metrics.horizontalAdvance(line) for line in label.text().splitlines()), default=0)
        limit = max(140, round(self.viewport().width() * .78))
        width = min(limit, max(70, widest + 30))
        bounds = metrics.boundingRect(QRect(0, 0, width - 28, 100000),
                                      Qt.TextFlag.TextWordWrap, label.text())
        label.setFixedSize(width, max(label.heightForWidth(width), bounds.height() + 22))
        row = label.parentWidget()
        sender = row.layout().itemAt(0).widget()
        row.setFixedHeight(sender.sizeHint().height() + row.layout().spacing() + label.height())

    def bubble(self, text, own):
        row = QWidget()
        row.setObjectName("bubbleRow")
        alignment = Qt.AlignmentFlag.AlignRight if own else Qt.AlignmentFlag.AlignLeft
        layout = QVBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        sender = QLabel("Tú" if own else "Taller")
        sender.setObjectName("sender")
        layout.addWidget(sender, alignment=alignment)
        label = QLabel(text)
        label.setObjectName("ownBubble" if own else "tallerBubble")
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        label.setWordWrap(True)
        layout.addWidget(label, alignment=alignment)
        self.size_bubble(label)
        self.rows.insertWidget(self.rows.count()-1, row)
        self.messages.append((row,label))
        if len(self.messages) > 80:
            old, _ = self.messages.pop(0)
            self.rows.removeWidget(old)
            old.deleteLater()
        QTimer.singleShot(0,self.to_bottom)
        return label

    def transcript(self, text):
        self.reply = None
        self.bubble(text, True)

    def append(self, text):
        if self.reply is None:
            self.reply = self.bubble(text, False)
            return
        scrollbar = self.verticalScrollBar()
        follow = scrollbar.maximum() - scrollbar.value() < 45
        self.reply.setText(self.reply.text() + text)
        self.size_bubble(self.reply)
        if follow:
            QTimer.singleShot(0,self.to_bottom)

    def clear(self):
        self.reply = None
        for row, _ in self.messages:
            self.rows.removeWidget(row)
            row.deleteLater()
        self.messages.clear()


class Companion(QMainWindow):
    def __init__(self, target=""):
        super().__init__()
        self.target = target
        self.setWindowTitle("Voz del Taller")
        self.setWindowIcon(QIcon.fromTheme("taller-dictado"))
        self.resize(660, 506)
        self.signals = Signals(self)
        self.engine = Engine(self.signals)
        self.worker = None
        self.turn_voice = False
        self.closed = False
        self.interrupted = False
        self.resetting = False
        body = QWidget()
        self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        heading = QHBoxLayout()
        title = QLabel("Voz del Taller")
        title.setObjectName("title")
        heading.addWidget(title, 1)
        self.reset_button = QPushButton("Nueva conversación")
        self.reset_button.clicked.connect(self.reset_conversation)
        heading.addWidget(self.reset_button)
        layout.addLayout(heading)
        self.status = QLabel("Listo · escribe o pulsa Escuchar")
        layout.addWidget(self.status)
        self.chat = Chat()
        layout.addWidget(self.chat, 1)
        self.input = QLineEdit()
        self.input.setPlaceholderText("«Prepara un encargo: busco jazz y quiero revisar el wifi»")
        self.input.returnPressed.connect(self.typed)
        input_row = QHBoxLayout()
        input_row.addWidget(self.input, 1)
        attach = QPushButton("Adjuntar CSV")
        attach.clicked.connect(self.attach_csv)
        input_row.addWidget(attach)
        self.plan_button = QPushButton("Preparar plan")
        self.plan_button.clicked.connect(self.prepare_typed)
        input_row.addWidget(self.plan_button)
        layout.addLayout(input_row)
        tools = QHBoxLayout()
        layout.addLayout(tools)
        self.mic = QPushButton("Escuchar")
        self.mic.clicked.connect(self.listen)
        tools.addWidget(self.mic)
        self.stop = QPushButton("Interrumpir")
        self.stop.clicked.connect(self.interrupt)
        tools.addWidget(self.stop)
        self.speak = QCheckBox("Voz")
        self.speak.setChecked(True)
        tools.addWidget(self.speak)
        self.continuous = QCheckBox("Seguir escuchando")
        tools.addWidget(self.continuous)
        self.model = QComboBox()
        for key, (title, filename, _) in MODELS.items():
            if (ASSETS / "models" / filename).is_file():
                self.model.addItem(title, key)
        if available_mib() < MODELS["gemma4e2"][2]:
            self.model.setCurrentIndex(max(0, self.model.findData("qwen2")))
        tools.addWidget(self.model)
        speech_tools = QHBoxLayout()
        layout.addLayout(speech_tools)
        speech_tools.addWidget(QLabel("Timbre"))
        self.settings = QSettings("Taller", "Voz")
        self.voice = QComboBox()
        for key, (title, filename, *_options) in VOICES.items():
            if (ASSETS / "voices" / filename).is_file():
                self.voice.addItem(title, key)
        self.voice.setCurrentIndex(max(0, self.voice.findData(self.settings.value("timbre", "cobre"))))
        self.voice.currentIndexChanged.connect(lambda: self.settings.setValue("timbre", self.voice.currentData()))
        speech_tools.addWidget(self.voice, 1)
        self.preview_button = QPushButton("Probar voz")
        self.preview_button.clicked.connect(self.preview)
        speech_tools.addWidget(self.preview_button)
        self.setStyleSheet("""
            QWidget { background:#292821; color:#f0e2c8; }
            QLabel#title { font: bold 24px "DejaVu Serif"; color:#edca9d; padding:6px; }
            QLineEdit { background:#353229; border:1px solid #79664c; border-radius:6px; padding:8px; }
            QWidget#chatBackground { background:#232119; }
            QWidget#bubbleRow { background:transparent; }
            QScrollArea { border:1px solid #66543d; border-radius:8px; }
            QLabel#sender { color:#ceb892; padding:0 6px; font-size:11px; }
            QLabel#ownBubble { background:#46462f; border:1px solid #787951; border-radius:12px; padding:9px 12px; }
            QLabel#tallerBubble { background:#392e23; border:1px solid #886745; border-radius:12px; padding:9px 12px; }
            QPushButton { background:#483b2d; border:1px solid #a68a62; border-radius:6px; padding:7px; }
            QPushButton:disabled { color:#b5a68e; }
        """)
        self.signals.status.connect(self.status.setText)
        self.signals.transcript.connect(lambda text: self.chat.transcript(text) if not self.resetting else None)
        self.signals.piece.connect(self.add)
        self.signals.error.connect(lambda text: self.chat.bubble(text, False) if not self.resetting else None)
        self.signals.finished.connect(self.finished)
        self.escape = QShortcut(QKeySequence("Esc"), self, activated=self.interrupt)

    def add(self, text):
        if not self.resetting:
            self.chat.append(text)

    def reset_conversation(self):
        if self.resetting:
            return
        self.resetting = True
        self.turn_voice = False
        self.reset_button.setEnabled(False)
        self.interrupt()
        self.input.clear()
        self.chat.clear()
        self.finish_reset()

    def finish_reset(self):
        if self.worker and self.worker.is_alive():
            QTimer.singleShot(60, self.finish_reset)
            return
        self.engine.history.clear()
        self.engine.pending_plan = None
        self.resetting = False
        self.reset_button.setEnabled(True)
        self.status.setText("Conversación nueva · escribe o pulsa Escuchar")
        self.input.setFocus()

    def start(self, text):
        if self.resetting or (self.worker and self.worker.is_alive()):
            return
        self.interrupted = False
        self.engine.stop_event.clear()
        self.turn_voice = text is None
        self.mic.setEnabled(False)
        self.preview_button.setEnabled(False)
        self.status.setText("Preparando el encargo…" if text else "Escuchando…")
        args = (text, self.model.currentData(), self.speak.isChecked(), self.target, self.voice.currentData())
        self.worker = threading.Thread(target=self.engine.process, args=args, daemon=True)
        self.worker.start()

    def preview(self):
        if self.resetting or (self.worker and self.worker.is_alive()):
            return
        self.interrupted = False
        self.turn_voice = False
        self.engine.stop_event.clear()
        self.mic.setEnabled(False)
        self.preview_button.setEnabled(False)
        self.status.setText("Probando el timbre…")
        self.worker = threading.Thread(target=self.engine.preview_voice, args=(self.voice.currentData(),), daemon=True)
        self.worker.start()

    def typed(self):
        text = self.input.text().strip()
        if text and (not self.worker or not self.worker.is_alive()):
            self.input.clear()
            self.start(text)

    def attach_csv(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "CSV para el comparador", str(HOME / "Documents"), "Archivos CSV (*.csv)")
        if paths:
            if len(paths) > 6 or any('"' in path for path in paths):
                self.status.setText("Selecciona hasta seis CSV con nombres sin comillas.")
                return
            attached = ", ".join(f'"{path}"' for path in paths)
            base = self.input.text().strip() or "Crea un proyecto llamado Comparador de presupuestos, con un script Python que compare mis CSV"
            self.input.setText(base + ". Usa estos CSV: " + attached)
            self.input.setFocus()

    def prepare_typed(self):
        text = self.input.text().strip()
        if not text:
            self.input.setFocus()
            return
        if not self.worker or not self.worker.is_alive():
            self.input.clear()
            self.start(text if plan_request(text) is not None else f"Prepara un encargo: {text}")

    def listen(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.start(None)

    def interrupt(self):
        self.interrupted = True
        self.engine.interrupt(unload=True)
        self.status.setText("Interrumpido")

    def finished(self):
        self.mic.setEnabled(True)
        self.preview_button.setEnabled(True)
        if self.resetting:
            return
        self.status.setText("Interrumpido" if self.interrupted else "Listo")
        if self.turn_voice and self.continuous.isChecked() and not self.interrupted and not self.closed:
            QTimer.singleShot(420, lambda: self.listen() if not self.interrupted and not self.resetting else None)

    def closeEvent(self, event):
        self.closed = True
        self.interrupt()
        self.engine.history.clear()
        event.accept()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--listen", action="store_true")
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setDesktopFileName("taller-voz")
    target = active_context()
    running = QLocalSocket()
    running.connectToServer(str(VOICE_SOCKET))
    if running.waitForConnected(130):
        running.write(json.dumps({"listen": args.listen, "window": target}).encode() + b"\n")
        running.waitForBytesWritten(400)
        return 0
    QLocalServer.removeServer(str(VOICE_SOCKET))
    window = Companion(target)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(str(VOICE_SOCKET)):
        raise RuntimeError("No se pudo reservar la ventana de voz del Taller.")

    def action():
        handle = server.nextPendingConnection()
        if not handle.bytesAvailable():
            handle.waitForReadyRead(80)
        packet = bytes(handle.readAll()).strip()
        try:
            request = json.loads(packet)
        except (ValueError,TypeError):
            request = {}
        window.target = request.get("window", "no-context")
        window.showNormal()
        window.raise_()
        window.activateWindow()
        if request.get("listen"):
            window.listen()
        handle.disconnectFromServer()

    server.newConnection.connect(action)
    window.show()
    if args.listen:
        QTimer.singleShot(220, window.listen)
    code = app.exec()
    window.engine.interrupt(unload=True)
    window.engine.terminate(window.engine.server)
    server.close()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
