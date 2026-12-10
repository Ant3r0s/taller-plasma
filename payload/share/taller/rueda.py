#!/usr/bin/env python3
"""On-demand Qt radial menu for the Taller desktop."""
import argparse
import math
import os
import subprocess
import sys
import time
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QCursor, QFont, QIcon, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import QApplication, QWidget

from mesas import context

HOME = Path.home()
DATA = HOME / ".local/share/taller"
ICONS = HOME / ".local/share/icons/Taller/scalable/apps"
PYTHON = "/usr/bin/python"
ATTACH = ("gtk-launch", "taller-agentes.desktop")
ROOT = (
    ("Voz", "voz", (PYTHON, str(DATA / "assistant.py"), "--listen")),
    ("Captura", "captura", "capture"),
    ("Mesas", "mesas", (PYTHON, str(DATA / "mesas.py"))),
    ("Ventana", "ventana", "window"),
    ("Audio", "audio", "sound"),
    ("Sofá", "sofa", (PYTHON, str(DATA / "workspace.py"), "scene", "sofa")),
    ("Agentes", "agentes", ATTACH),
    ("Curro", "curro", (PYTHON, str(DATA / "workspace.py"), "scene", "curro")),
)
WINDOW = tuple((name, "ventana", (str(DATA / "acciones-ventana"), *args))
    for name,args in (
        ("A la izquierda", ("izquierda",)), ("Al HDMI", ("mueve","--screen","hdmi")),
        ("A la derecha", ("derecha",)), ("Al portátil", ("mueve","--screen","portatil")),
        ("Maximizar", ("maximiza",)), ("Minimizar", ("minimiza",)),
        ("Traer aquí", ("aqui",)), ("Restaurar", ("restaura",)),
    ))
SOUND = (
    ("Pausa / seguir", "audio", ("playerctl","play-pause")),
    ("Subir volumen", "audio", ("wpctl","set-volume","--limit","1.0","@DEFAULT_AUDIO_SINK@","5%+")),
    ("Siguiente", "audio", ("playerctl","next")),
    ("Bajar volumen", "audio", ("wpctl","set-volume","@DEFAULT_AUDIO_SINK@","5%-")),
    ("Silenciar", "audio", ("wpctl","set-mute","@DEFAULT_AUDIO_SINK@","toggle")),
    ("Salidas", "audio", ("systemsettings","kcm_pulseaudio")),
)
CAPTURE = (
    ("Capturar zona", "captura", ("spectacle","--region")),
    ("Leer zona · OCR", "archivo", (PYTHON,str(HOME / ".local/share/taller-estacion/main.py"),"capture")),
)
GROUPS = {"root": ("Taller", ROOT), "window": ("Ventana", WINDOW),
          "sound": ("Audio", SOUND), "capture": ("Captura",CAPTURE)}
COLORS = {name: QColor(value) for name,value in {
    "ivory":"#f4dfbd","copper":"#b58a61","muted":"#beac91","ink":"#221f19",
    "plate":"#302920","focus":"#5a4433","rule":"#574635","green":"#c0c99a"
}.items()}


class Wheel(QWidget):
    def __init__(self, target, benchmark=False):
        super().__init__(flags=Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.resize(560,500)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setWindowTitle("Rueda de cobre · Taller")
        self.target = target
        self.group = "root"
        self.selected = 0
        self.icons = {}
        self.benchmark = benchmark
        self.first_paint = False
        for _, items in GROUPS.values():
            for _,icon,_ in items:
                self.icons[icon] = QIcon(str(ICONS / f"taller-{icon}.svg"))

    @property
    def elements(self):
        return GROUPS[self.group][1]

    def button(self, index):
        center = QPointF(self.width() / 2, self.height() / 2 - 4)
        angle = -math.pi / 2 + math.tau * index / len(self.elements)
        x = center.x() + 191 * math.cos(angle)
        y = center.y() + 160 * math.sin(angle)
        return QRectF(x - 64,y - 31,128,62)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        disk = QRectF(8,8,self.width()-16,self.height()-16)
        fill = QRadialGradient(disk.center(),330)
        fill.setColorAt(0,QColor("#403124"))
        fill.setColorAt(1,COLORS["ink"])
        painter.setPen(QPen(COLORS["copper"],1.5))
        painter.setBrush(fill)
        painter.drawRoundedRect(disk,27,27)
        center = QPointF(self.width()/2,self.height()/2-4)
        for radius, color in [(104,"rule"),(92,"copper"),(82,"rule")]:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(COLORS[color],1))
            painter.drawEllipse(center, radius, radius)
        icon = self.icons["mesas"]
        icon.paint(painter,int(center.x()-24),int(center.y()-63),48,48)
        painter.setFont(QFont("DejaVu Serif", 20, QFont.Weight.DemiBold))
        painter.setPen(COLORS["ivory"])
        painter.drawText(QRectF(170,center.y()-11,220,32), Qt.AlignmentFlag.AlignCenter,GROUPS[self.group][0])
        painter.setFont(QFont("Noto Sans", 10))
        painter.setPen(COLORS["muted"])
        painter.drawText(QRectF(180,center.y()+28,200,25),Qt.AlignmentFlag.AlignCenter,
                         "Rueda de cobre" if self.group == "root" else "Esc para volver")
        for index,(text,icon,_) in enumerate(self.elements):
            rect = self.button(index)
            picked = index == self.selected
            painter.setPen(QPen(COLORS["copper" if picked else "rule"],1.1))
            painter.setBrush(COLORS["focus" if picked else "plate"])
            painter.drawRoundedRect(rect,11,11)
            self.icons[icon].paint(painter,int(rect.center().x()-14),int(rect.top()+5),28,28)
            painter.setFont(QFont("Noto Sans",9,QFont.Weight.DemiBold))
            painter.setPen(COLORS["green"])
            painter.drawText(QRectF(rect.x()+8,rect.y()+5,17,14),Qt.AlignmentFlag.AlignCenter,str(index+1))
            painter.setPen(COLORS["ivory"])
            painter.drawText(rect.adjusted(4,32,-4,-4),Qt.AlignmentFlag.AlignCenter,text)
        painter.setPen(COLORS["muted"])
        painter.setFont(QFont("Noto Sans",9))
        painter.drawText(QRectF(10,self.height()-46,self.width()-20,26),Qt.AlignmentFlag.AlignCenter,
                         "1–8 para elegir    ·    Flechas y retorno    ·    Esc para salir")
        painter.end()
        if self.benchmark and not self.first_paint:
            self.first_paint = True
            print(f"FRAME {time.monotonic_ns()}",flush=True)

    def hover_index(self,pos):
        return next((index for index in range(len(self.elements)) if self.button(index).contains(pos)),None)

    def mouseMoveEvent(self,event):
        index = self.hover_index(event.position())
        if index is not None and index != self.selected:
            self.selected = index
            self.update()

    def mouseReleaseEvent(self,event):
        if event.button() == Qt.MouseButton.RightButton:
            self.back()
        else:
            index = self.hover_index(event.position())
            if index is not None:
                self.activate(index)

    def back(self):
        if self.group == "root":
            self.close()
        else:
            self.group = "root"
            self.selected = 0
            self.update()

    def activate(self,index):
        options = self.elements
        action = options[index][2]
        if isinstance(action,str):
            self.group = action
            self.selected = 0
            self.update()
            return
        env = os.environ.copy()
        env["TALLER_WINDOW_ID"] = self.target
        cmd = list(action)
        if self.group == "window" and self.target:
            cmd.extend(["--window",self.target])
        try:
            subprocess.Popen(cmd,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL,start_new_session=True)
        except OSError as error:
            subprocess.Popen(["notify-send","-a","Taller","Rueda",str(error)])
        self.close()

    def keyPressEvent(self,event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.back()
        elif key in (Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Space):
            self.activate(self.selected)
        elif Qt.Key.Key_1 <= key < Qt.Key.Key_1 + len(self.elements):
            self.activate(key - Qt.Key.Key_1)
        elif key in (Qt.Key.Key_Right,Qt.Key.Key_Down,Qt.Key.Key_Tab):
            self.selected = (self.selected + 1) % len(self.elements)
            self.update()
        elif key in (Qt.Key.Key_Left,Qt.Key.Key_Up,Qt.Key.Key_Backtab):
            self.selected = (self.selected - 1) % len(self.elements)
            self.update()
        else:
            super().keyPressEvent(event)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--benchmark", action="store_true")
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setDesktopFileName("taller-rueda")
    try:
        target = context()
    except Exception:
        target = ""
    if not target:
        target = "no-context"
    wheel = Wheel(target,args.benchmark)
    cursor = QCursor.pos()
    screen = app.screenAt(cursor) or app.primaryScreen()
    if screen:
        area = screen.availableGeometry()
        wheel.setScreen(screen)
        x = min(max(area.x(),cursor.x()-wheel.width()//2),area.right()-wheel.width()+1)
        y = min(max(area.y(),cursor.y()-wheel.height()//2),area.bottom()-wheel.height()+1)
        wheel.move(x,y)
    wheel.show()
    if args.benchmark:
        QTimer.singleShot(5000, wheel.close)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
