#!/usr/bin/env python3
"""On-demand Taller manual, tool launcher and window finder."""
from pathlib import Path
import configparser
import sys
import unicodedata

from PyQt6.QtCore import Qt, QProcess
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QPushButton, QTabWidget, QTextBrowser, QVBoxLayout, QWidget,
)

from mesas import manipulate, query

HERE = Path(__file__).resolve().parent
APPS = HERE.parent / "applications"
ROLE = Qt.ItemDataRole.UserRole
PALETTE = """
QWidget { background: #29261e; color: #f0dfc2; font-size: 13px; }
QLabel#title { font: bold 26px 'DejaVu Serif'; color: #f2d5a5; }
QLabel#hint { color: #c9b698; }
QTabWidget::pane { border: 1px solid #6f5940; border-radius: 6px; }
QTabBar::tab, QPushButton {
    background: #373025; border: 1px solid #6f5940; padding: 8px 13px; border-radius: 5px;
}
QTabBar::tab:selected, QPushButton:hover { background: #554331; border-color: #b98f61; }
QPushButton:disabled { color: #95856d; }
QLineEdit, QTextBrowser, QListWidget {
    background: #302b22; border: 1px solid #6f5940; border-radius: 5px; padding: 6px;
    selection-background-color: #705235; selection-color: #fff2d6;
}
QLineEdit:focus, QListWidget:focus, QPushButton:focus { border-color: #cba372; }
QListWidget::item { padding: 8px; }
QListWidget::item:hover { background: #493b2c; }
"""


def folded(text):
    return "".join(char for char in unicodedata.normalize("NFKD", text.casefold())
                   if not unicodedata.combining(char))


def applications():
    for path in sorted(APPS.glob("taller-*.desktop")):
        if path.stem in {"taller-cuaderno", "taller-localizar"}:
            continue
        config = configparser.ConfigParser(interpolation=None)
        config.read(path, encoding="utf-8")
        entry = config["Desktop Entry"]
        if entry.getboolean("Hidden", False) or entry.getboolean("NoDisplay", False):
            continue
        yield (entry.get("Name[es]", entry["Name"]), entry.get("Comment[es]", entry.get("Comment", "")),
               path.name, entry.get("Icon", ""))


def windows():
    return query("""
        return windows.slice().reverse().map(w => {
            const screen = w.output.name === 'eDP-1' ? 'Portátil' :
                (w.output.name.startsWith('HDMI') ? 'HDMI' : w.output.name);
            const location = w.onAllDesktops ? 'todos los escritorios' :
                w.desktops.map(d => 'escritorio ' + (desks.indexOf(d) + 1)).join(', ');
            return [w.caption || app(w), [app(w),screen,location,w.minimized ? 'minimizada' : ''].filter(Boolean).join(' · '),
                    identity(w), w.icon.name || 'window'];
        });
    """)


class FinderPage(QWidget):
    def __init__(self, placeholder, action, callback):
        super().__init__()
        self.entries = []
        self.callback = callback
        layout = QVBoxLayout(self)
        self.search = QLineEdit(placeholderText=placeholder, clearButtonEnabled=True)
        self.results = QListWidget()
        self.status = QLabel(objectName="hint", wordWrap=True)
        self.go = QPushButton(action)
        self.extra = QPushButton("Actualizar")
        self.extra.hide()
        buttons = QHBoxLayout()
        buttons.addWidget(self.status, 1)
        buttons.addWidget(self.extra)
        buttons.addWidget(self.go)
        layout.addWidget(self.search)
        layout.addWidget(self.results, 1)
        layout.addLayout(buttons)
        self.search.textChanged.connect(self.render)
        self.search.returnPressed.connect(self.activate)
        for key, step in (("Down", 1), ("Up", -1)):
            shortcut = QShortcut(QKeySequence(key), self.search)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(lambda delta=step: self.select(delta))
        self.results.itemActivated.connect(self.activate)
        self.results.currentItemChanged.connect(lambda: self.go.setEnabled(bool(self.results.currentItem())))
        self.go.clicked.connect(self.activate)
        self.render()

    def select(self, step):
        row = self.results.currentRow() + step
        self.results.setCurrentRow(max(0, min(row, self.results.count() - 1)))

    def render(self):
        terms = folded(self.search.text()).split()
        self.results.clear()
        for title, detail, key, icon in self.entries:
            if all(word in folded(title + " " + detail) for word in terms):
                item = QListWidgetItem(title + ("\n" + detail if detail else ""))
                item.setData(ROLE, key)
                item.setIcon(QIcon(icon) if icon.startswith("/") else QIcon.fromTheme(icon))
                self.results.addItem(item)
        if self.results.count():
            self.results.setCurrentRow(0)
        self.go.setEnabled(self.results.count() > 0)
        self.status.setText(f"{self.results.count()} disponibles" if self.results.count() else "Sin coincidencias.")

    def activate(self):
        item = self.results.currentItem()
        if item:
            try:
                self.callback(item.data(ROLE))
            except (OSError, RuntimeError, ValueError) as error:
                self.status.setText(str(error))


class Notebook(QMainWindow):
    def __init__(self, tab):
        super().__init__()
        self.setWindowTitle("Cuaderno del Taller")
        self.resize(820, 630)
        self.setMinimumSize(460, 390)
        frame = QWidget()
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(17, 15, 17, 14)
        layout.addWidget(QLabel("Cuaderno del Taller", objectName="title"))
        layout.addWidget(QLabel("Guía de órdenes y acceso directo a todas las herramientas", objectName="hint"))
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.setCentralWidget(frame)

        manual = QTextBrowser()
        document = (HERE / "cuaderno.html").read_text(encoding="utf-8")
        manual.setHtml(document)
        self.tabs.addTab(manual, "Manual")

        self.tools = FinderPage("Busca una herramienta…", "Abrir herramienta", self.launch)
        self.tools.entries = sorted(applications(), key=lambda entry: folded(entry[0]))
        self.tools.render()
        self.tabs.addTab(self.tools, "Herramientas")

        self.finder = FinderPage("Busca por título, aplicación o pantalla…", "Traer aquí", self.bring)
        self.finder.extra.show()
        self.finder.extra.clicked.connect(self.refresh_windows)
        self.tabs.addTab(self.finder, "Localizar ventanas")
        self.tabs.currentChanged.connect(self.tab_changed)
        self.tabs.setCurrentIndex(tab)

    def launch(self, desktop_file):
        success, _pid = QProcess.startDetached("/usr/bin/gtk-launch", [desktop_file])
        if not success:
            raise RuntimeError("No se pudo arrancar la herramienta.")
        self.tools.status.setText("Herramienta abierta.")

    def refresh_windows(self):
        try:
            self.finder.entries = windows()
            self.finder.render()
        except (OSError, RuntimeError) as error:
            self.finder.entries = []
            self.finder.render()
            self.finder.status.setText(str(error))

    def tab_changed(self, tab):
        if tab == 1:
            self.tools.search.setFocus()
        if tab == 2:
            self.refresh_windows()
            self.finder.search.setFocus()

    def bring(self, window):
        manipulate("aqui", window=window)
        self.close()


def main():
    app = QApplication(sys.argv[:1])
    app.setDesktopFileName("taller-cuaderno")
    app.setStyleSheet(PALETTE)
    window = Notebook(2 if "--ventanas" in sys.argv else 1 if "--herramientas" in sys.argv else 0)
    window.show()
    if "--ventanas" in sys.argv:
        window.finder.search.setFocus()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
