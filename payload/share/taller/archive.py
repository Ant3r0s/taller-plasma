#!/usr/bin/env python3
"""On-demand local search through approved folders, including individual PDF pages."""
import argparse
import json
import os
import subprocess
import time
import unicodedata
from pathlib import Path

HOME = Path.home()
CONFIG = HOME / ".config/taller/archivo.json"
DEFAULT = HOME / "Documents/Taller/Entrada"
TEXT = {".txt", ".md", ".csv", ".rst", ".log"}
IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
MAX_BYTES = 24 * 1024 * 1024


def allowed(path):
    resolved = path.expanduser().resolve()
    if HOME not in resolved.parents or any(part.startswith(".") for part in resolved.relative_to(HOME).parts):
        raise ValueError("Elige una carpeta visible dentro de tu usuario.")
    return resolved


def sources():
    if not CONFIG.exists():
        return [DEFAULT]
    return [allowed(Path(path)) for path in json.loads(CONFIG.read_text())]


def add_source(path):
    selected = allowed(path)
    if not selected.is_dir():
        raise ValueError("Elige una carpeta que exista.")
    folders = list(dict.fromkeys([*sources(), selected]))
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    temporary = CONFIG.with_suffix(".tmp")
    temporary.write_text(json.dumps(list(map(str, folders))), encoding="utf-8")
    temporary.replace(CONFIG)


def parse_pages(path, ocr=False):
    extension = path.suffix.lower()
    if extension == ".pdf":
        result = subprocess.run(["pdftotext", "-layout", "-f", "1", "-l", "60", str(path), "-"],
                                capture_output=True, timeout=4, check=False)
        text = result.stdout.decode(errors="replace")
        if not text.strip("\f\n \t") and ocr:
            # Explicit OCR on the selected scan. Three pages keep the Ryzen responsive.
            from tempfile import TemporaryDirectory
            with TemporaryDirectory(prefix="taller-ocr-") as workdir:
                stem = Path(workdir) / "pagina"
                subprocess.run(["pdftoppm", "-f", "1", "-l", "3", "-r", "160", "-png",
                                str(path), str(stem)], capture_output=True, timeout=15, check=True)
                return [image_text(page) for page in sorted(Path(workdir).glob("pagina-*.png"))]
        return text.split("\f")
    if extension in IMAGES and ocr:
        return [image_text(path)]
    if extension in TEXT:
        with path.open(encoding="utf-8", errors="replace") as stream:
            return [stream.read(1_000_000)]
    return []


def image_text(path):
    data = HOME / ".local/share/taller-estacion/tessdata"
    result = subprocess.run(["tesseract", str(path), "stdout", "--tessdata-dir", str(data),
                             "-l", "spa+eng"], capture_output=True, text=True, timeout=15, check=True)
    return result.stdout


def fold(text):
    return "".join(char for char in unicodedata.normalize("NFD", text.casefold())
                   if not unicodedata.combining(char))


def search(query):
    query = query.strip().strip('"“”')
    if not query:
        raise ValueError("Indica qué quieres buscar.")
    terms = [term for term in fold(query).split() if term not in {"el", "la", "los", "las", "de", "del", "en", "un", "una"}]
    terms = terms or [fold(query)]
    results = []
    end = time.monotonic() + 14
    checked = 0

    def summary(limited):
        extra = "\nSe alcanzó el límite de tiempo o archivos." if limited else ""
        return ("\n".join(results) if results else "Sin coincidencias en las carpetas seleccionadas.") + extra

    for folder in sources():
        for dirname, children, names in os.walk(folder, followlinks=False):
            children[:] = sorted(child for child in children if not child.startswith(".") and child not in {"node_modules", "__pycache__", "venv"})
            for name in sorted(names):
                if time.monotonic() > end or checked >= 480:
                    return summary(True)
                path = Path(dirname) / name
                if name.startswith(".") or path.suffix.lower() not in TEXT | {".pdf"} or path.is_symlink():
                    continue
                try:
                    if path.stat().st_size > MAX_BYTES:
                        continue
                    checked += 1
                    for number, page in enumerate(parse_pages(path), 1):
                        cleaned = " ".join(page.split())
                        normalized = fold(cleaned)
                        if cleaned and all(term in normalized for term in terms):
                            line = next((line.strip() for line in page.splitlines()
                                         if any(term in fold(line) for term in terms)), cleaned)
                            page_label = f" · pág. {number}" if path.suffix.lower() == ".pdf" else ""
                            results.append(f"{path}{page_label}\n  {line[:160]}")
                            if len(results) >= 10:
                                return summary(False)
                except (OSError, subprocess.SubprocessError):
                    continue
    return summary(False)


def gui():
    from PyQt6.QtWidgets import QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
    app = QApplication([])
    app.setDesktopFileName("taller-archivo")
    window = QDialog()
    window.setWindowTitle("Archivo del Taller")
    layout = QVBoxLayout(window)
    label = QLabel()
    label.setWordWrap(True)
    layout.addWidget(QLabel("Carpetas que consulta el agente Lector"))
    layout.addWidget(label)
    row = QHBoxLayout()
    layout.addLayout(row)
    add = QPushButton("Añadir carpeta")
    clear = QPushButton("Restablecer")
    row.addWidget(add)
    row.addWidget(clear)
    layout.addWidget(QLabel("En Taller di «busca en mis documentos presupuesto de abril».\n"
                           "Para un escaneo, usa «extrae texto de ~/…/archivo.pdf»."))
    def refresh():
        label.setText("\n".join(str(path) for path in sources()))
    def choose():
        directory = QFileDialog.getExistingDirectory(window, "Añadir carpeta", str(HOME / "Documents"))
        if directory:
            try:
                add_source(Path(directory))
                refresh()
            except ValueError as error:
                label.setText(str(error))
    def reset():
        CONFIG.unlink(missing_ok=True)
        refresh()
    add.clicked.connect(choose)
    clear.clicked.connect(reset)
    refresh()
    window.resize(530, 210)
    window.show()
    return app.exec()


def extract(filename):
    path = allowed(Path(filename))
    if path.suffix.lower() not in TEXT | IMAGES | {".pdf"} or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("Selecciona un PDF, imagen o texto de hasta 24 MB dentro de tu usuario.")
    pages = parse_pages(path, ocr=True)
    snippet = "\n".join(page.strip() for page in pages if page.strip())[:1800]
    return f"{path.name}\n{snippet}" if snippet else "Sin texto extraíble en las páginas revisadas."


def last_photo():
    result = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True, timeout=3, check=True)
    downloads = allowed(Path(result.stdout.strip()))
    candidates = []
    for folder in dict.fromkeys((downloads, DEFAULT)):
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            if path.name.startswith(".") or path.is_symlink() or path.suffix.lower() not in IMAGES:
                continue
            stat = path.stat()
            age = time.time() - stat.st_mtime
            if path.is_file() and 0 <= age < 600 and stat.st_size <= MAX_BYTES:
                candidates.append((stat.st_mtime, path))
    if not candidates:
        subprocess.run(["notify-send", "-a", "Taller", "Archivo", "No hay imágenes recibidas en los últimos 10 minutos."], check=False)
        return
    _, source = max(candidates)
    body = image_text(source).strip()
    if not body:
        subprocess.run(["notify-send", "-a", "Taller", "Archivo", "No encontré texto legible en la imagen."], check=False)
        return
    tag = time.strftime("%Y%m%d-%H%M%S")
    dest = DEFAULT / f"OCR-{tag}-{source.stem}.txt"
    with dest.open("x", encoding="utf-8") as file:
        file.write(body + "\n")
    subprocess.run(["notify-send", "-a", "Taller", "Archivo", f"OCR guardado en {dest.name}"], check=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--buscar")
    parser.add_argument("--extraer")
    parser.add_argument("--ultima-foto", action="store_true")
    args = parser.parse_args()
    DEFAULT.mkdir(parents=True, exist_ok=True)
    if args.buscar:
        print(search(args.buscar))
    elif args.extraer:
        print(extract(args.extraer))
    elif args.ultima_foto:
        last_photo()
    else:
        raise SystemExit(gui())
