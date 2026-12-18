"""Componentes reutilizables de la interfaz."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

# Descripción de cómo hacer cada gesto (para la biblioteca y la asignación).
GESTURE_HELP = {
    "open_palm": "Los cinco dedos estirados, palma hacia la cámara.",
    "fist": "Mano cerrada, nudillos hacia la cámara.",
    "pinch": "Punta del pulgar con punta del índice; medio, anular y meñique recogidos.",
    "double_pinch": "Dos pellizcos seguidos en menos de medio segundo.",
    "two_fingers": "Índice y medio estirados (V); los demás recogidos.",
    "thumb_up": "Puño con el pulgar hacia arriba.",
    "thumb_down": "Puño con el pulgar hacia abajo.",
    "index_pointing": "Solo el índice estirado (activa el modo puntero).",
    "ok_sign": "Aro entre pulgar e índice; medio, anular y meñique estirados.",
    "swipe_left": "Mover la mano rápido hacia tu izquierda.",
    "swipe_right": "Mover la mano rápido hacia tu derecha.",
    "move_up": "Mover la mano rápido hacia arriba.",
    "move_down": "Mover la mano rápido hacia abajo.",
    "wave": "Mano abierta moviéndose de lado a lado (saludo).",
    "knob_rotate": "Pellizco sostenido y girar la mano: derecha sube, izquierda baja.",
}

EXTRA_NAMES = {"pointer": "Puntero", "-": "-"}


def gesture_name(config, gesture_id: str) -> str:
    g = config.get(gesture_id)
    return g.name if g else EXTRA_NAMES.get(gesture_id, gesture_id)


TYPE_NAMES = {"static": "Posición", "dynamic": "Movimiento", "sequence": "Secuencia",
              "continuous": "Continuo"}


class Card(QFrame):
    """Tarjeta de estado: etiqueta pequeña y valor grande."""

    def __init__(self, label: str, value: str = "-", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)
        self.label = QLabel(label)
        self.label.setObjectName("cardLabel")
        self.value = QLabel(value)
        self.value.setObjectName("cardValue")
        self.value.setTextFormat(Qt.RichText)
        lay.addWidget(self.label)
        lay.addWidget(self.value)

    def set(self, text: str, color: str | None = None) -> None:
        self.value.setText(f"<span style='color:{color}'>{text}</span>" if color else text)


def page_header(title: str, subtitle: str = "") -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 8)
    t = QLabel(title)
    t.setObjectName("title")
    lay.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("subtitle")
        s.setWordWrap(True)
        lay.addWidget(s)
    return w
