"""Reviewed Python projects and isolated desktop smoke tests."""
import ast
from dataclasses import dataclass
from html import escape
import json
import re
import subprocess
import tempfile
import unicodedata
from pathlib import Path

PROJECT_ROOT = Path.home() / "Documents/Taller/Proyectos"
MAX_SOURCE = 14000
FILES = {"python": "main.py", "calculadora": "main.py", "presupuesto": "main.py",
         "javascript": "main.js", "lua": "main.lua"}
CSV_PATH = re.compile(r'''["“«]((?:~/|/)[^"”»\n]+?\.csv)["”»]|((?:~/|/)[^\s,;"'<>]+\.csv)''', re.I)


@dataclass(frozen=True)
class Project:
    name: str
    goal: str
    language: str
    inputs: tuple[str, ...] = ()
CALCULATOR = '''#!/usr/bin/env python3
"""Calculadora aritmética. Ejecuta sin argumentos para el modo interactivo."""
import ast
import operator
import sys

OPERATIONS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Mod: operator.mod,
}


def calculate(expression):
    def read(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            return -read(node.operand) if isinstance(node.op, ast.USub) else read(node.operand)
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATIONS:
            return OPERATIONS[type(node.op)](read(node.left), read(node.right))
        raise ValueError("Usa números, paréntesis y los signos +, -, *, / o %.")

    if len(expression) > 160:
        raise ValueError("La expresión es demasiado larga.")
    return read(ast.parse(expression.strip(), mode="eval").body)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(calculate(" ".join(sys.argv[1:])))
    else:
        print("Calculadora del Taller. Escribe «salir» para cerrar.")
        while True:
            try:
                expression = input("Cálculo > ")
                if expression.strip().casefold() == "salir":
                    break
                print(calculate(expression))
            except (EOFError, KeyboardInterrupt):
                break
            except (ArithmeticError, SyntaxError, ValueError) as error:
                print(f"Error: {error}")
'''
PRESUPUESTO = '''#!/usr/bin/env python3
"""Compara importe base, IVA y envío en CSV o con datos de ejemplo."""
import csv
from decimal import Decimal
import io
import json
import sys


def money(value):
    cleaned = str(value).strip().replace("€", "").replace(" ", "").replace("%", "")
    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    amount = Decimal(cleaned)
    if not amount.is_finite() or not 0 <= amount <= 1000000000:
        raise ValueError(f"Importe inválido: {value}")
    return amount


def rows_from_csv(text):
    dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,\\t")
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    for row in reader:
        fields = {key.strip().lower().replace("í", "i"): value for key, value in row.items() if key}
        name = fields.get("proveedor") or fields.get("nombre")
        base = fields.get("precio_base") or fields.get("precio") or fields.get("base")
        if not name or not base:
            raise ValueError("Cada fila necesita proveedor y precio_base.")
        yield name, base, fields.get("envio") or "0", fields.get("iva_pct") or fields.get("iva") or "21"


def compare(rows):
    totals = []
    for supplier, base_raw, shipping_raw, tax_raw in rows:
        if len(totals) >= 300 or len(supplier) > 160:
            raise ValueError("Usa hasta 300 filas y nombres de proveedor de hasta 160 caracteres.")
        base, shipping, tax = map(money, (base_raw, shipping_raw, tax_raw))
        total = (base + base * tax / 100 + shipping).quantize(Decimal("0.01"))
        totals.append((supplier, total))
    totals.sort(key=lambda row: row[1])
    if not totals:
        raise ValueError("El comparador necesita al menos una fila.")
    return {"filas": [(name, str(total)) for name, total in totals],
            "ahorro": str(totals[-1][1] - totals[0][1])}


if __name__ == "__main__":
    payload = sys.stdin.read()
    files = json.loads(payload) if payload else []
    source = (row for text in files for row in rows_from_csv(text)) if files else [
        ("Proveedor A", "100", "10", "21"),
        ("Proveedor B", "120.50", "5", "21"),
        ("Proveedor C", "95", "15", "21"),
    ]
    print(json.dumps(compare(source), ensure_ascii=False))
'''


def project_request(text):
    text = unicodedata.normalize("NFC", text).strip()
    match = re.fullmatch(
        r"(?:(?:taller|forja|oye|prepara un encargo)[.:, ]+)?"
        r"(?:crea(?:me)?|haz(?:me)?|genera) (?:una |un )?(?:carpeta|proyecto) "
        r"(?:llamad[ao]|con el nombre(?: de)?) "
        r"(.+?)(?:[,.:;]\s*|\s+(?:y\s+)?(?=dentro\b|con\b))(.+)", text, re.I | re.S)
    if not match:
        if re.search(r"^(?:(?:taller|forja|oye)[,: ]+)?(?:crea(?:me)?|haz(?:me)?|genera)\b", text, re.I) and re.search(
                r"\b(?:script|programa|proyecto|calculadora)\b", text, re.I):
            raise ValueError("Para preparar el proyecto, dime «Crea una carpeta llamada NOMBRE, dentro un script en Python, JavaScript o Lua que…».")
        return None
    goal = match[2].strip()
    if not re.search(r"\b(?:script|programa|proyecto|c[oó]digo|calculadora|python|javascript|lua)\b", goal, re.I):
        return None
    if re.search(r"\ben\s+(?:c\+\+|c#|rust|ruby|php|bash|java|go)(?=$|[\s,.;])", goal, re.I):
        raise ValueError("El banco de pruebas de Forja admite Python, JavaScript con Node y Lua.")
    inputs = tuple(dict.fromkeys(first or second for first, second in CSV_PATH.findall(goal)))
    language = "javascript" if re.search(r"\b(?:javascript|node(?:\.js)?|js)\b", goal, re.I) else (
        "lua" if re.search(r"\blua\b", goal, re.I) else "python")
    if inputs and language != "python":
        raise ValueError("El comparador de CSV y su informe están disponibles en Python. Indica Python para usar esos archivos.")
    if (inputs and not re.search(r"presupuestos?|proveedores?", goal, re.I)) or len(inputs) > 6:
        raise ValueError("Forja admite hasta seis CSV seleccionados para el comparador de presupuestos.")
    if re.search(r"csv\b", goal, re.I) and re.search(r"presupuestos?|proveedores?", goal, re.I) and not inputs and not re.search(
            r"\b(?:ejemplo|ficticios|inventados)\b", goal, re.I):
        raise ValueError("Para usar presupuestos reales, adjunta los CSV en la Voz o escribe sus rutas entre comillas en la Mesa.")
    return Project(project_name(match[1]), goal, language, inputs)


def project_name(name):
    if not isinstance(name, str):
        raise ValueError("Indica un nombre válido para la carpeta.")
    name = " ".join(name.strip(" «»\"'“”").split())
    if not re.fullmatch(r"[\w][\w -]{0,59}", name) or name in {".", ".."}:
        raise ValueError("Usa letras, números, espacios o guiones para la carpeta del proyecto.")
    return name


def project_path(name):
    root = PROJECT_ROOT
    if root.resolve() != root.absolute():
        raise ValueError("La carpeta de proyectos del Taller debe ser una ruta real.")
    return root / project_name(name)


def code_check(source, kind="python"):
    if not isinstance(source, str) or not source.strip() or len(source) > MAX_SOURCE:
        raise ValueError("El script supera el tamaño permitido o está vacío.")
    if kind in {"javascript", "lua"}:
        return source.rstrip() + "\n"
    try:
        tree = ast.parse(source, filename="main.py")
    except SyntaxError as error:
        raise ValueError(f"El código no compila. Revisa la línea {error.lineno}.") from error
    safe = {"argparse", "ast", "collections", "csv", "datetime", "decimal", "functools", "io",
            "itertools", "json", "math", "operator", "random", "re", "statistics", "string", "sys", "time"}
    for node in ast.walk(tree):
        imports = [n.name for n in node.names] if isinstance(node, ast.Import) else []
        if isinstance(node, ast.ImportFrom):
            imports.append(node.module or "")
        if any(name not in safe for name in imports):
            raise ValueError("Forja admite scripts de consola con módulos estándar de cálculo y texto.")
        if isinstance(node, ast.Name) and node.id in {"__import__", "eval", "exec", "open", "compile", "breakpoint"}:
            raise ValueError("El script necesita una operación fuera del banco de pruebas.")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise ValueError("El script necesita una operación fuera del banco de pruebas.")
    return source.rstrip() + "\n"


def sandbox(path, arguments, kind="python", check=False):
    filename = FILES[kind]
    script = "/app/" + filename
    if kind == "javascript":
        runtime = ["/usr/bin/node", "--jitless", "--max-old-space-size=64"]
        runtime += ["--check", script] if check else [script]
    elif kind == "lua":
        runtime = ["/usr/bin/lua", "-E"]
        runtime += ["-e", 'assert(loadfile("/app/main.lua", "t"))'] if check else [script]
    else:
        runtime = ["/usr/bin/python", "-I", "-B", script]
    return ["/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib", "/lib64",
            "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
            "--ro-bind", str(path), script, "--chdir", "/app", "--",
            "/usr/bin/prlimit", "--cpu=8", "--as=" + ("2147483648" if kind == "javascript" else "402653184"),
            "--fsize=65536", "--nproc=40", "--", *runtime, *arguments]


def check_source(source, kind):
    source = code_check(source, kind)
    if kind in {"javascript", "lua"}:
        with tempfile.TemporaryDirectory(prefix="forja-sintaxis-") as directory:
            path = Path(directory) / FILES[kind]
            path.write_text(source, encoding="utf-8")
            result = subprocess.run(sandbox(path, [], kind, check=True), capture_output=True, timeout=12)
            if result.returncode:
                raise ValueError("El script no pasó la revisión de sintaxis.\n" +
                                 result.stderr.decode(errors="replace")[-1700:].strip())
    return source


def csv_input(inputs):
    roots = [Path.home() / name for name in ("Documents", "Documentos", "Downloads", "Descargas")]
    texts = []
    for value in inputs:
        candidate = Path(value).expanduser()
        real = candidate.resolve()
        if not candidate.is_absolute() or candidate.is_symlink() or not real.is_file() or real.suffix.casefold() != ".csv" or not any(
                root.resolve() in real.parents for root in roots):
            raise ValueError("Selecciona CSV reales dentro de Documentos o Descargas.")
        with real.open("rb") as file:
            contents = file.read(160_001)
        if len(contents) > 160_000:
            raise ValueError(f"{real.name} supera 160 KB.")
        texts.append(contents.decode("utf-8-sig"))
    return json.dumps(texts, ensure_ascii=False).encode()


def save_report(destination, sample):
    data = json.loads(sample)
    rows = "".join(f"<tr><td>{escape(name)}</td><td>{escape(amount)} €</td></tr>" for name, amount in data["filas"])
    cheapest, price = data["filas"][0]
    savings = data["ahorro"]
    report = destination / "informe.html"
    with report.open("x", encoding="utf-8") as file:
        file.write(
            '<!doctype html><html lang="es"><meta charset="utf-8"><title>Comparador · Taller</title>'
            '<style>body{background:#29261e;color:#f0dfc2;font:17px sans-serif;max-width:760px;margin:6vh auto;padding:24px}'
            'h1{font-family:serif;color:#edca9d}table{width:100%;border-collapse:collapse}'
            'td,th{padding:10px;border-bottom:1px solid #776044;text-align:left}td:last-child{text-align:right}</style>'
            f'<h1>Comparador de presupuestos</h1><p>Mejor precio: {escape(cheapest)} · {escape(price)} €</p>'
            '<table><thead><tr><th>Proveedor</th><th>Total</th></tr></thead><tbody>'
            f'{rows}</tbody></table><p>Ahorro frente al más caro: {escape(savings)} €.</p></html>'
        )
    return f"Mejor precio: {cheapest} · {price} €. Ahorro frente al más caro: {savings} €. Informe: {report}"


def create_and_test(name, source, kind, inputs=()):
    destination = project_path(name)
    source = code_check(source, kind)
    payload = csv_input(inputs) if kind == "presupuesto" else b""
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        destination.mkdir(mode=0o700)
    except FileExistsError as error:
        raise ValueError(f"Ya existe {destination.name}. Elige un nombre distinto.") from error
    script = destination / FILES[kind]
    try:
        with script.open("x", encoding="utf-8") as file:
            file.write(source)
    except OSError:
        if not any(destination.iterdir()):
            destination.rmdir()
        raise
    arguments = ["(2+3)*4"] if kind == "calculadora" else []
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        try:
            result = subprocess.run(sandbox(script, arguments, kind), input=payload,
                                    stdout=output, stderr=errors, timeout=12)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f"Guardé {script}. La prueba se detuvo al alcanzar 12 segundos.") from error
        output.seek(0)
        sample = output.read(65536 if kind == "presupuesto" else 2200).decode(errors="replace").strip()
        errors.seek(0)
        diagnostic = errors.read(2200).decode(errors="replace").strip()
    if result.returncode:
        raise RuntimeError(f"Guardé {script}. La prueba salió con código {result.returncode}.\n{diagnostic or sample}")
    if kind == "calculadora" and sample == "20":
        subprocess.Popen(["/usr/bin/alacritty", "--title", "Calculadora · Forja",
                          "-e", *sandbox(script, [])], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return f"Guardé {script}. Prueba (2+3)*4 = 20. Abrí una terminal para que pruebes la calculadora."
    if kind == "presupuesto":
        return f"Guardé {script}. {save_report(destination, sample)}"
    return f"Guardé {script}. Prueba local terminada.\n{sample or 'El script terminó sin imprimir texto.'}"
