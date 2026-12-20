"""Graphics items for the Raspberry Pi 4, the breadboard, parts and jumper wires."""

import json
import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QPainter, QPainterPath, QPainterPathStroker, QPen, QRadialGradient,
)
from PySide6.QtWidgets import (
    QGraphicsItem, QGraphicsObject, QGraphicsPathItem, QGraphicsProxyWidget, QGraphicsScene,
    QGraphicsView, QInputDialog, QMenu,
)

from ..gpio_devices import KEYPAD_KEYS
from ..widgets import LCDDisplay, SevenSegmentDisplay
from .circuit import (
    GROUND_PINS, LED_COLORS, POWER_PINS, RAIL_Y, ROW_Y, format_ohms, hole_label, hole_terminal, is_hole,
    parse_hole, pin_description, pin_label, resistor_bands,
)

G = 16.0  # Pixels per 0.1" breadboard hole.
MM = G / 2.54
PI_ORIGIN = QPointF(96, 352)
PART_MIME = "application/x-rpi-sim-part"
WIRE_COLORS = {
    "Red": "#e0483e", "Black": "#2b2b2b", "Yellow": "#f2c94c", "Green": "#6fcf97", "Blue": "#56ccf2",
    "Orange": "#f2994a", "Purple": "#bb6bd9", "White": "#eeeeee",
}


def round_pen(color, width):
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    return pen


def grid_point(x, y):
    return QPointF(x * G, y * G)


def header_point(physical):
    column = (physical - 1) // 2
    y = 4.77 if physical % 2 else 2.23
    return PI_ORIGIN + QPointF((8.37 + 2.54 * column) * MM, y * MM)


class BreadboardItem(QGraphicsItem):
    def __init__(self, columns):
        super().__init__()
        self.columns = columns
        self.setZValue(-10)
        self.setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)

    def boundingRect(self):
        return QRectF(-20, -24, (self.columns - 1) * G + 40, 17 * G + 48)

    def paint(self, painter, _option, _widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.boundingRect().adjusted(1, 1, -1, -1)
        painter.setPen(QPen(QColor("#cfc8b8"), 1.5))
        painter.setBrush(QColor("#f4f0e6"))
        painter.drawRoundedRect(rect, 7, 7)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#e6e0d1"))
        painter.drawRect(QRectF(rect.left(), 8 * G - 4, rect.width(), G + 8))
        width = (self.columns - 1) * G
        for y, (side, sign) in RAIL_Y.items():
            color = QColor("#d64545" if sign == "+" else "#3c6fd6")
            line_y = y * G + (-G * 0.55 if y in (0, 16) else G * 0.55)
            painter.setPen(QPen(color, 1.6))
            painter.drawLine(QPointF(0, line_y), QPointF(width, line_y))
            painter.setPen(color)
            font = QFont()
            font.setPixelSize(12)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(QRectF(-19, y * G - 8, 16, 16), Qt.AlignmentFlag.AlignCenter, sign)
            painter.drawText(QRectF(width + 3, y * G - 8, 16, 16), Qt.AlignmentFlag.AlignCenter, sign)
        font = QFont()
        font.setPixelSize(9)
        painter.setFont(font)
        painter.setPen(QColor("#8b8574"))
        for row, y in ROW_Y.items():
            painter.drawText(QRectF(-19, y * G - 7, 14, 14), Qt.AlignmentFlag.AlignCenter, row)
            painter.drawText(QRectF(width + 5, y * G - 7, 14, 14), Qt.AlignmentFlag.AlignCenter, row)
        for x in range(self.columns):
            if x == 0 or (x + 1) % 5 == 0:
                for label_y in (2 * G, 15 * G):
                    painter.drawText(QRectF(x * G - 10, label_y - 7, 20, 14), Qt.AlignmentFlag.AlignCenter, str(x + 1))
        painter.setBrush(QColor("#3d3a33"))
        painter.setPen(Qt.PenStyle.NoPen)
        for y in (*ROW_Y.values(), *RAIL_Y):
            for x in range(self.columns):
                if is_hole(x, y, self.columns):
                    painter.drawRect(QRectF(x * G - 2.6, y * G - 2.6, 5.2, 5.2))


class PiItem(QGraphicsItem):
    """A Raspberry Pi 4 Model B drawn to scale with its 40-pin header along the top edge."""

    def __init__(self):
        super().__init__()
        self.setPos(PI_ORIGIN)
        self.setZValue(-10)
        self.setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)
        self.pin_states = {}

    def boundingRect(self):
        return QRectF(-2 * MM, -16 * MM, 92 * MM, 76 * MM)

    def paint(self, painter, _option, _widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.save()
        painter.scale(MM, MM)
        pen = lambda color, width=0.25: QPen(QColor(color), width)

        def box(x, y, w, h, fill, outline="#00000000", radius=0.6):
            painter.setPen(pen(outline))
            painter.setBrush(QColor(fill))
            painter.drawRoundedRect(QRectF(x, y, w, h), radius, radius)

        box(0, 0, 85, 56, "#1d7a45", "#0f5530", 3)
        painter.setPen(pen("#2a9157", 0.18))
        for y in (14, 18, 44):
            painter.drawLine(QPointF(18, y), QPointF(60, y))
        for x, y in ((3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5)):
            painter.setPen(pen("#d8b65a", 0.7))
            painter.setBrush(QColor("#0c1a12"))
            painter.drawEllipse(QPointF(x, y), 1.4, 1.4)
        # Ports on the right edge and bottom edge.
        box(66, 2.5, 21, 14, "#b8bec6", "#7d848d")
        for y in (4.3, 10.3):
            box(68, y, 17, 4, "#1b1b1b")
        box(66, 19.5, 21, 14, "#b8bec6", "#7d848d")
        for y in (21.3, 27.3):
            box(68, y, 17, 4, "#2d5fc4")
        box(63.5, 38, 23.5, 16, "#b8bec6", "#7d848d")
        box(66, 41, 18, 10, "#2a2a2a")
        box(6.7, 50.5, 9, 6.5, "#a9b0b8", "#6b7178", 1.5)
        box(22.5, 51.5, 7, 5, "#a9b0b8", "#6b7178", 1)
        box(36, 51.5, 7, 5, "#a9b0b8", "#6b7178", 1)
        box(49.5, 47, 7, 9.5, "#222222", "#000000", 1)
        painter.setBrush(QColor("#000000"))
        painter.drawEllipse(QPointF(53, 54.5), 1.6, 1.6)
        # Chips.
        box(22, 24, 15.5, 15.5, "#c4cad1", "#8e959e", 0.8)
        box(42, 26.5, 12, 11, "#1e1e1e")
        box(6, 10, 12, 10, "#c9ced4", "#8e959e")
        box(56, 39, 5, 5, "#1e1e1e")
        box(1.5, 18, 3.5, 20, "#e8e2d0", "#a8a28f", 0.3)
        box(45, 41, 3.5, 13, "#e8e2d0", "#a8a28f", 0.3)
        painter.setPen(QColor("#4b5058"))
        font = QFont()
        font.setPointSizeF(1.7)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(22, 24, 15.5, 15.5), Qt.AlignmentFlag.AlignCenter, "BCM2711")
        painter.drawText(QRectF(6, 10, 12, 10), Qt.AlignmentFlag.AlignCenter, "Wi‑Fi")
        painter.setPen(QColor("#e9f4ec"))
        font.setPointSizeF(2.4)
        painter.setFont(font)
        painter.drawText(QPointF(8, 46.5), "Raspberry Pi 4 Model B")
        font.setPointSizeF(1.5)
        font.setBold(False)
        painter.setFont(font)
        painter.drawText(QPointF(8, 49.2), "simulated · 40-pin GPIO header")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#ff4d4d"))
        painter.drawEllipse(QPointF(2, 46), 0.6, 0.6)
        painter.setBrush(QColor("#55ff88" if any(self.pin_states.values()) else "#225533"))
        painter.drawEllipse(QPointF(2, 48.2), 0.6, 0.6)
        # Header.
        box(7.1, 0.96, 50.8, 5.08, "#151515", "#000000", 0.3)
        painter.restore()
        self._paint_header(painter)

    def _paint_header(self, painter):
        font = QFont()
        font.setPixelSize(8)
        font.setBold(True)
        painter.setFont(font)
        for physical in range(1, 41):
            center = header_point(physical) - PI_ORIGIN
            state = self.pin_states.get(physical)
            if physical in POWER_PINS:
                color = "#ff7b54" if POWER_PINS[physical] == "5V" else "#ffb347"
            elif physical in GROUND_PINS:
                color = "#6b6b6b"
            elif state == "out-high":
                color = "#5cff9d"
            elif state == "out-low":
                color = "#2f7f52"
            elif state == "in":
                color = "#64b5ff"
            else:
                color = "#d9b44a"
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawRect(QRectF(center.x() - 3.6, center.y() - 3.6, 7.2, 7.2))
            painter.setBrush(QColor("#00000055"))
            painter.drawRect(QRectF(center.x() - 1.4, center.y() - 1.4, 2.8, 2.8))
            label = pin_label(physical).replace("GPIO", "")
            painter.setPen(QColor("#e8ecf2" if physical % 2 == 0 else "#d5f5e1"))
            painter.save()
            if physical % 2 == 0:
                painter.translate(center.x() + 3, center.y() - 8)
                painter.rotate(-60)
                painter.drawText(QPointF(0, 0), label)
            else:
                painter.translate(center.x() - 3, center.y() + 8)
                painter.rotate(60)
                painter.drawText(QPointF(0, 6), label)
            painter.restore()


class PartItem(QGraphicsObject):
    edited = Signal(str)          # part ID: the part's position, rotation or properties changed
    interacted = Signal(str)      # part ID: the user pressed the button or triggered the sensor
    remove_requested = Signal(str)

    def __init__(self, part):
        super().__init__()
        self.part = part
        self.visual = {}
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setZValue(5)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._pressing = False
        self._latched = False
        self._start = None
        self.motion_timer = QTimer(self, singleShot=True, interval=3000)
        self.motion_timer.timeout.connect(self._end_motion)
        self.lcd = None
        if part.kind == "lcd":
            self.lcd = LCDDisplay()
            self.lcd.setFixedSize(int(20 * G), int(4.6 * G))
            proxy = QGraphicsProxyWidget(self)
            proxy.setWidget(self.lcd)
            proxy.setPos(2.4 * G, -0.4 * G)
            proxy.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            proxy.setZValue(1)
        self.display = None
        if part.kind == "seven_segment":
            self.display = SevenSegmentDisplay()
            self.display.setMinimumHeight(0)
            self.display.setFixedSize(int(8 * G), int(2.4 * G))
            proxy = QGraphicsProxyWidget(self)
            proxy.setWidget(self.display)
            proxy.setPos(-1.5 * G, 0.3 * G)
            proxy.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            proxy.setZValue(1)
        self.sync_from_model()

    def sync_from_model(self):
        self.prepareGeometryChange()
        self.setPos(grid_point(self.part.x, self.part.y))
        self.setRotation(90 * self.part.rotation)
        self.setToolTip(self._tooltip())
        self.update()

    def _tooltip(self):
        kind, props = self.part.kind, self.part.props
        lines = {
            "resistor": lambda: f"{format_ohms(props['ohms'])} resistor",
            "led": lambda: f"{props['color'].capitalize()} LED · long leg (+) on the left",
            "rgb_led": lambda: (f"RGB LED (common {props['common']}) · legs: red, common "
                                f"({'+' if props['common'] == 'anode' else '−'}, longest), green, blue"
                                + ("\nCommon anode: a colour lights when its GPIO is LOW"
                                   if props["common"] == "anode" else "")),
            "button": lambda: "Push button · click and hold the cap to press it",
            "buzzer": lambda: "Active buzzer · sounds on a steady HIGH · + leg on the left",
            "passive_buzzer": lambda: "Passive buzzer · needs a PWM signal to sound · + leg on the left",
            "seven_segment": lambda: (f"4-digit 7-segment display (common {props['common']}) · top legs: D1 A F D2 D3 B"
                                      " · bottom legs: E D DP C G D4\nPut a 100 Ω resistor in each segment line;"
                                      " the digit pins go straight to GPIOs"),
            "dht11": lambda: (f"DHT11 module · {props['temperature']:g} °C, {props['humidity']} % · legs: S (data), +, −"
                              "\nSelect it to change the readings"),
            "ultrasonic": lambda: (f"HC-SR04 · {props['distance']:g} cm · legs: VCC, TRIG, ECHO, GND · needs 5 V"
                                   "\nSelect it to change the distance"),
            "ir": lambda: "IR receiver module · legs: S (out), +, −\nSelect it to use the remote",
            "keypad": lambda: "4×4 membrane keypad · legs: R1–R4, C1–C4 · click and hold a key to press it",
            "mpu6050": lambda: "MPU6050 (GY-521) · I²C 0x68, or 0x69 with AD0 high\nSelect it to change the motion",
            "pir": lambda: "PIR motion sensor · click the dome to trigger motion · legs: VCC, OUT, GND",
            "lcd": lambda: f"LCD1602 with I²C backpack at 0x{props['address']:02X} · pins: GND, VCC, SDA, SCL",
        }
        return lines[kind]() + "\nDrag to move · R rotates · Delete removes · right-click for options"

    def body_rect(self):
        return {
            "resistor": QRectF(0.6 * G, -0.42 * G, 2.8 * G, 0.84 * G),
            "led": QRectF(-0.25 * G, -1.45 * G, 1.5 * G, 1.25 * G),
            "rgb_led": QRectF(0.4 * G, -1.75 * G, 2.2 * G, 1.55 * G),
            "button": QRectF(-0.45 * G, -0.35 * G, 2.9 * G, 3.7 * G),
            "buzzer": QRectF(-0.1 * G, -1.6 * G, 3.2 * G, 3.2 * G),
            "pir": QRectF(-1.4 * G, -4.6 * G, 4.8 * G, 4.1 * G),
            "lcd": QRectF(0.7 * G, -1.3 * G, 23.8 * G, 7.0 * G),
            "passive_buzzer": QRectF(-0.1 * G, -1.6 * G, 3.2 * G, 3.2 * G),
            "seven_segment": QRectF(-2.0 * G, -0.6 * G, 10 * G, 4.2 * G),
            "dht11": QRectF(-0.9 * G, -5.2 * G, 3.8 * G, 4.7 * G),
            "ultrasonic": QRectF(-6.9 * G, -8.4 * G, 17.8 * G, 7.9 * G),
            "ir": QRectF(-0.6 * G, -2.4 * G, 3.2 * G, 2.0 * G),
            "keypad": QRectF(-1.2 * G, -11.6 * G, 9.4 * G, 11.1 * G),
            "mpu6050": QRectF(-0.7 * G, -6.2 * G, 8.4 * G, 5.7 * G),
        }[self.part.kind]

    def boundingRect(self):
        rect = self.body_rect()
        for dx, dy in (leg[1:] for leg in self.part.spec.legs):
            rect = rect.united(QRectF(dx * G - 4, dy * G - 4, 8, 8))
        return rect.adjusted(-6, -6, 6, 6)

    def shape(self):
        path = QPainterPath()
        if self.part.kind in ("buzzer", "passive_buzzer"):
            path.addEllipse(self.body_rect())
        else:
            path.addRoundedRect(self.body_rect(), 4, 4)
        return path

    def _key_rect(self, row, column):
        return QRectF((-0.8 + 2.25 * column) * G, (-11.1 + 2.25 * row) * G, 1.9 * G, 1.9 * G)

    def _key_at(self, point):
        return next(((row, column) for row in range(4) for column in range(4)
                     if self._key_rect(row, column).contains(point)), None)

    def _cap_contains(self, point):
        if self.part.kind == "keypad":
            return self._key_at(point) is not None
        if self.part.kind == "button":
            return QPointF(point - QPointF(G, 1.5 * G)).manhattanLength() < 1.4 * G
        if self.part.kind == "pir":
            return QPointF(point - QPointF(G, -2.6 * G)).manhattanLength() < 2.2 * G
        return False

    # Interaction

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._cap_contains(event.pos()):
            if self.part.kind == "keypad":
                self._pressing = self._key_at(event.pos())
                self.part.keys.add(self._pressing)
            elif self.part.kind == "button":
                self._pressing = True
                self.part.pressed = True
            else:
                self.part.active = True
                self.motion_timer.start()
            self.interacted.emit(self.part.id)
            self.update()
            event.accept()
            return
        self._start = (self.part.x, self.part.y)
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self._pressing:
            if self.part.kind == "keypad":
                self.part.keys.discard(self._pressing)
            else:
                self.part.pressed = self._latched
            self._pressing = False
            self.interacted.emit(self.part.id)
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        x, y = round(self.pos().x() / G), round(self.pos().y() / G)
        if self._start is not None and (x, y) != self._start:
            for item in self.scene().selectedItems() if self.scene() else ():
                if isinstance(item, PartItem):
                    item.part.x, item.part.y = round(item.pos().x() / G), round(item.pos().y() / G)
            self.edited.emit(self.part.id)
        self._start = None

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            return QPointF(round(value.x() / G) * G, round(value.y() / G) * G)
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged and self.scene():
            self.scene().part_moved(self)
        return super().itemChange(change, value)

    def _end_motion(self):
        if not self._latched:
            self.part.active = False
            self.interacted.emit(self.part.id)
            self.update()

    def rotate(self):
        self.part.rotation = (self.part.rotation + 1) % 4
        self.sync_from_model()
        self.edited.emit(self.part.id)

    def contextMenuEvent(self, event):
        menu = QMenu()
        menu.addAction("Rotate (R)", self.rotate)
        part = self.part
        if part.kind == "resistor":
            values = menu.addMenu("Resistance")
            for ohms in (100, 220, 330, 1000, 4700, 10_000, 100_000):
                action = values.addAction(format_ohms(ohms), lambda ohms=ohms: self._set_prop("ohms", ohms))
                action.setCheckable(True)
                action.setChecked(part.props["ohms"] == ohms)
            values.addAction("Other…", self._custom_ohms)
        elif part.kind == "led":
            colors = menu.addMenu("Color")
            for color in LED_COLORS:
                action = colors.addAction(color.capitalize(), lambda color=color: self._set_prop("color", color))
                action.setCheckable(True)
                action.setChecked(part.props["color"] == color)
        elif part.kind == "lcd":
            addresses = menu.addMenu("I²C address")
            for address in (0x27, 0x3F):
                action = addresses.addAction(f"0x{address:02X}", lambda a=address: self._set_prop("address", a))
                action.setCheckable(True)
                action.setChecked(part.props["address"] == address)
        elif part.kind in ("seven_segment", "rgb_led"):
            common = menu.addMenu("Type")
            for value in ("cathode", "anode"):
                action = common.addAction(f"Common {value}", lambda value=value: self._set_prop("common", value))
                action.setCheckable(True)
                action.setChecked(part.props["common"] == value)
        elif part.kind in ("button", "pir"):
            action = menu.addAction("Hold pressed" if part.kind == "button" else "Keep detecting motion")
            action.setCheckable(True)
            action.setChecked(self._latched)
            action.toggled.connect(self._set_latched)
        menu.addSeparator()
        menu.addAction("Delete", lambda: self.remove_requested.emit(part.id))
        menu.exec(event.screenPos())

    def _set_latched(self, latched):
        self._latched = latched
        if self.part.kind == "button":
            self.part.pressed = latched
        else:
            self.part.active = latched
        self.interacted.emit(self.part.id)
        self.update()

    def _custom_ohms(self):
        value, ok = QInputDialog.getInt(None, "Resistance", "Resistance in ohms:", int(self.part.props["ohms"]), 1, 10_000_000)
        if ok:
            self._set_prop("ohms", value)

    def _set_prop(self, key, value):
        self.part.props[key] = value
        self.setToolTip(self._tooltip())
        self.update()
        self.edited.emit(self.part.id)

    # Painting

    def paint(self, painter, _option, _widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        getattr(self, f"_paint_{self.part.kind}")(painter)
        unplugged = self.visual.get("unplugged", ())
        for index, (_, dx, dy) in enumerate(self.part.spec.legs):
            point = QPointF(dx * G, dy * G)
            painter.setPen(QPen(QColor("#5a5f66"), 0.8))
            painter.setBrush(QColor("#f2a93b" if index in unplugged else "#c9ced6"))
            painter.drawEllipse(point, 2.6, 2.6)
        if self.isSelected():
            painter.setPen(QPen(QColor("#7aa7ff"), 1.4, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(self.body_rect().adjusted(-3, -3, 3, 3), 5, 5)

    def _lead(self, painter, start, end, width=1.8):
        painter.setPen(round_pen(QColor("#a8adb5"), width))
        painter.drawLine(start, end)

    def _glow(self, painter, center, radius, color, strength):
        if strength <= 0:
            return
        glow = QColor(color)
        gradient = QRadialGradient(center, radius)
        glow.setAlphaF(min(0.85, 0.85 * strength))
        gradient.setColorAt(0, glow)
        glow.setAlphaF(0)
        gradient.setColorAt(1, glow)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(gradient))
        painter.drawEllipse(center, radius, radius)

    def _paint_resistor(self, painter):
        self._lead(painter, QPointF(0, 0), QPointF(4 * G, 0))
        body = self.body_rect()
        painter.setPen(QPen(QColor("#a88d63"), 0.8))
        painter.setBrush(QColor("#e0c69a"))
        painter.drawRoundedRect(body, 6, 6)
        for index, color in enumerate(resistor_bands(self.part.props["ohms"])):
            x = body.left() + 7 + index * 7.5 + (6 if index == 3 else 0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawRect(QRectF(x, body.top() + 0.5, 3.6, body.height() - 1))

    def _paint_led(self, painter):
        color, _ = LED_COLORS.get(self.part.props["color"], LED_COLORS["red"])
        self._lead(painter, QPointF(0, 0), QPointF(0, -0.45 * G))
        self._lead(painter, QPointF(G, 0), QPointF(G, -0.35 * G))
        self._dome(painter, QPointF(0.5 * G, -0.85 * G), 0.62 * G, color, self.visual.get("brightness", [0])[0])

    def _dome(self, painter, center, radius, color, brightness, overload=False):
        self._glow(painter, center, radius * 3.2, color, brightness)
        base = QColor(color)
        lit = base.lighter(100 + int(60 * brightness))
        dark = QColor(color)
        dark.setAlphaF(0.45)
        painter.setPen(QPen(QColor(color).darker(170), 0.8))
        painter.setBrush(lit if brightness > 0 else dark)
        painter.drawEllipse(center, radius, radius)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 110))
        painter.drawEllipse(center + QPointF(-radius * 0.35, -radius * 0.35), radius * 0.28, radius * 0.28)

    def _paint_rgb_led(self, painter):
        for index in range(4):
            self._lead(painter, QPointF(index * G, 0), QPointF(1.5 * G, -0.9 * G))
        brightness = self.visual.get("brightness", [0, 0, 0])
        mixed = QColor(*(min(255, int(40 + 215 * b)) if b > 0 else 40 for b in brightness))
        level = max(brightness)
        center = QPointF(1.5 * G, -1.0 * G)
        self._glow(painter, center, 2.6 * G, mixed, level)
        painter.setPen(QPen(QColor("#9aa3ad"), 0.8))
        painter.setBrush(mixed if level > 0 else QColor(230, 235, 240, 140))
        painter.drawEllipse(center, 0.75 * G, 0.75 * G)

    def _paint_button(self, painter):
        body = self.body_rect()
        painter.setPen(QPen(QColor("#111"), 0.8))
        painter.setBrush(QColor("#2a2d31"))
        painter.drawRoundedRect(body, 3, 3)
        painter.setBrush(QColor("#c3c8cf"))
        painter.drawRoundedRect(body.adjusted(3, 3, -3, -3), 2, 2)
        pressed = self.part.pressed
        center = QPointF(G, 1.5 * G)
        painter.setBrush(QColor("#2f6fd6" if pressed else "#e04b4b").darker(130 if pressed else 100))
        painter.setPen(QPen(QColor("#00000088"), 1))
        painter.drawEllipse(center, 0.95 * G - (1.5 if pressed else 0), 0.95 * G - (1.5 if pressed else 0))

    def _paint_buzzer(self, painter):
        body = self.body_rect()
        painter.setPen(QPen(QColor("#000"), 0.8))
        painter.setBrush(QColor("#1d1f22"))
        painter.drawEllipse(body)
        painter.setBrush(QColor("#0d0e10"))
        painter.drawEllipse(body.center(), 0.35 * G, 0.35 * G)
        painter.setPen(QColor("#f2f2f2"))
        font = QFont()
        font.setPixelSize(10)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(-0.05 * G, -1.25 * G, G, G), Qt.AlignmentFlag.AlignCenter, "+")
        if self.visual.get("sounding"):
            painter.setPen(QPen(QColor("#ffd166"), 1.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for radius in (2.0, 2.5):
                painter.drawArc(QRectF(body.center().x() - radius * G, body.center().y() - radius * G,
                                       2 * radius * G, 2 * radius * G), -35 * 16, 70 * 16)

    def _paint_passive_buzzer(self, painter):
        self._paint_buzzer(painter)
        painter.setPen(QColor("#9fdcb1"))
        font = QFont()
        font.setPixelSize(8)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(1.0 * G, 0.35 * G, G, 0.8 * G), Qt.AlignmentFlag.AlignCenter, "P")

    def _label(self, painter, rect, text, color="#e8f5ec", size=7, bold=False, align=Qt.AlignmentFlag.AlignCenter):
        painter.setPen(QColor(color))
        font = QFont()
        font.setPixelSize(size)
        font.setBold(bold)
        painter.setFont(font)
        painter.drawText(rect, align, text)

    def _pcb(self, painter, color, border):
        painter.setPen(QPen(QColor(border), 0.8))
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(self.body_rect(), 3, 3)

    def _leg_labels(self, painter, y, names, color="#e8f5ec"):
        for index, name in enumerate(names):
            self._label(painter, QRectF(index * G - 9, y, 18, 8), name, color, 6)

    def _paint_keypad(self, painter):
        self._pcb(painter, "#1f2329", "#0b0d10")
        for row, keys in enumerate(KEYPAD_KEYS):
            for column, key in enumerate(keys):
                pressed = (row, column) in self.part.keys
                painter.setPen(QPen(QColor("#0b0d10"), 0.8))
                painter.setBrush(QColor("#2f6fd6" if pressed else ("#e04b4b" if key in "ABCD" else "#d9dde3")))
                rect = self._key_rect(row, column)
                inset = 1.0 if pressed else 0.0
                painter.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), 3, 3)
                self._label(painter, rect, key, "#ffffff" if pressed else "#1b1e23", 11, True)
        self._leg_labels(painter, -1.2 * G, ("R1", "R2", "R3", "R4", "C1", "C2", "C3", "C4"), "#9aa3ad")

    def _paint_seven_segment(self, painter):
        self._pcb(painter, "#17191c", "#000000")
        for index, name in enumerate(("D1", "A", "F", "D2", "D3", "B")):
            self._label(painter, QRectF(index * G - 8, -0.55 * G, 16, 7), name, "#9aa3ad", 6)
        for index, name in enumerate(("E", "D", "DP", "C", "G", "D4")):
            self._label(painter, QRectF(index * G - 8, 3 * G + 2.6, 16, 7), name, "#9aa3ad", 6)

    def _paint_dht11(self, painter):
        body = self.body_rect()
        self._pcb(painter, "#2b6fd1", "#173f7a")
        grid = QRectF(body.left() + 4, body.top() + 4, body.width() - 8, body.height() - 16)
        painter.setPen(QPen(QColor("#9fc3f7"), 0.8))
        painter.setBrush(QColor("#3f86e8"))
        painter.drawRoundedRect(grid, 2, 2)
        for row in range(1, 6):
            y = grid.top() + row * grid.height() / 6
            painter.drawLine(QPointF(grid.left() + 3, y), QPointF(grid.right() - 3, y))
        props = self.part.props
        self._label(painter, QRectF(body.left(), body.bottom() - 12, body.width(), 8),
                    f"{props['temperature']:g}°C {props['humidity']}%", "#ffffff", 7, True)
        self._leg_labels(painter, -0.5 * G, ("S", "+", "−"))

    def _paint_ultrasonic(self, painter):
        body = self.body_rect()
        self._pcb(painter, "#1f5fb0", "#0f3466")
        for cx in (-3.4, 6.4):
            center = QPointF(cx * G, -4.6 * G)
            painter.setPen(QPen(QColor("#6d747d"), 1))
            painter.setBrush(QColor("#c9ced4"))
            painter.drawEllipse(center, 3.0 * G, 3.0 * G)
            painter.setBrush(QColor("#2a2d31"))
            painter.drawEllipse(center, 2.3 * G, 2.3 * G)
            painter.setPen(QPen(QColor("#3c4046"), 0.8))
            for radius in (0.6, 1.2, 1.8):
                painter.drawEllipse(center, radius * G, radius * G)
        self._label(painter, QRectF(-0.5 * G, -7.6 * G, 4 * G, 10), "HC-SR04", "#ffffff", 8, True)
        props = self.part.props
        reading = "no echo" if props["no_echo"] else f"{props['distance']:g} cm"
        self._label(painter, QRectF(-0.5 * G, -2.2 * G, 4 * G, 10), reading, "#ffe08a", 8, True)
        self._leg_labels(painter, -1.15 * G, ("VCC", "Trig", "Echo", "GND"))

    def _paint_ir(self, painter):
        body = self.body_rect()
        painter.setPen(QPen(QColor("#000"), 0.8))
        painter.setBrush(QColor("#1c1d20"))
        painter.drawRoundedRect(body, 3, 3)
        center = QPointF(G, body.top() + 0.2 * G)
        if self.visual.get("flash"):
            self._glow(painter, center, 2.6 * G, "#c08cff", 0.8)
        painter.setBrush(QColor("#2b2c31"))
        painter.drawEllipse(center, 0.85 * G, 0.85 * G)
        painter.setBrush(QColor(255, 255, 255, 40))
        painter.drawEllipse(center + QPointF(-4, -4), 3, 3)
        self._leg_labels(painter, -0.95 * G, ("S", "+", "−"), "#c7ccd3")

    def _paint_mpu6050(self, painter):
        body = self.body_rect()
        self._pcb(painter, "#283593", "#141b55")
        chip = QRectF(2.4 * G, -4.3 * G, 2.6 * G, 2.6 * G)
        painter.setBrush(QColor("#1b1b1b"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(chip)
        acceleration = self.part.props["acceleration"]
        center = chip.center()
        tip = center + QPointF(acceleration[0] * 1.4 * G, -acceleration[1] * 1.4 * G)
        painter.setPen(round_pen("#7fe4b2", 2))
        painter.drawLine(center, tip)
        painter.setBrush(QColor("#7fe4b2"))
        painter.drawEllipse(tip, 2.2, 2.2)
        self._label(painter, QRectF(body.left() + 2, body.top() + 2, body.width() - 4, 9), "GY-521  MPU-6050",
                    "#dfe5ff", 7, True)
        self._leg_labels(painter, -1.0 * G, ("VCC", "GND", "SCL", "SDA", "XDA", "XCL", "AD0", "INT"), "#dfe5ff")

    def _paint_pir(self, painter):
        body = self.body_rect()
        painter.setPen(QPen(QColor("#0b4a2a"), 0.8))
        painter.setBrush(QColor("#1b7f4a"))
        painter.drawRoundedRect(body, 3, 3)
        center = QPointF(G, -2.6 * G)
        active = self.part.active and self.visual.get("powered")
        if active:
            self._glow(painter, center, 3 * G, "#ff5a5a", 0.7)
        painter.setPen(QPen(QColor("#c9c9c9"), 0.8))
        painter.setBrush(QColor("#fbfbf7"))
        painter.drawEllipse(center, 1.7 * G, 1.7 * G)
        painter.setPen(QPen(QColor("#dedbd2"), 0.7))
        for radius in (0.6, 1.1):
            painter.drawEllipse(center, radius * G, radius * G)
        painter.setPen(QColor("#e8f5ec"))
        font = QFont()
        font.setPixelSize(7)
        painter.setFont(font)
        for index, label in enumerate(("VCC", "OUT", "GND")):
            painter.drawText(QRectF(index * G - 9, -0.75 * G, 18, 8), Qt.AlignmentFlag.AlignCenter, label)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#ff4040" if active else ("#5a1f1f" if self.visual.get("powered") else "#333")))
        painter.drawEllipse(QPointF(body.right() - 5, body.top() + 5), 2.2, 2.2)

    def _paint_lcd(self, painter):
        body = self.body_rect()
        painter.setPen(QPen(QColor("#0d2a6b"), 0.8))
        painter.setBrush(QColor("#1d4fb8"))
        painter.drawRoundedRect(body, 4, 4)
        painter.setBrush(QColor("#0f1620"))
        painter.drawRoundedRect(QRectF(2.1 * G, -0.7 * G, 20.6 * G, 5.2 * G), 3, 3)
        if self.lcd is not None and self.lcd.device is None:
            painter.setBrush(QColor("#323e41"))
            painter.drawRoundedRect(QRectF(2.4 * G, -0.4 * G, 20 * G, 4.6 * G), 6, 6)
        painter.setPen(QColor("#e3ecff"))
        font = QFont()
        font.setPixelSize(7)
        painter.setFont(font)
        for index, label in enumerate(("GND", "VCC", "SDA", "SCL")):
            painter.drawText(QRectF(0.75 * G, index * G - 4, 20, 8), Qt.AlignmentFlag.AlignVCenter, label)
        address = f"I²C 0x{self.part.props['address']:02X}"
        painter.drawText(QRectF(2.1 * G, 4.6 * G, 10 * G, 0.9 * G), Qt.AlignmentFlag.AlignVCenter, address)


class WireItem(QGraphicsPathItem):
    def __init__(self, wire, scene):
        super().__init__()
        self.wire = wire
        self.wiring_scene = scene
        self.override = {}
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setZValue(10)
        self.setAcceptHoverEvents(True)
        self.setPen(QPen(Qt.GlobalColor.transparent, 16))
        self.update_path()

    def endpoints(self):
        a = self.override.get("a") or self.wiring_scene.terminal_point(self.wire.a)
        b = self.override.get("b") or self.wiring_scene.terminal_point(self.wire.b)
        return a, b

    def update_path(self):
        a, b = self.endpoints()
        self.setPath(wire_path(a, b))
        self.setToolTip(f"{self.wiring_scene.terminal_name(self.wire.a)} ↔ {self.wiring_scene.terminal_name(self.wire.b)}"
                        "\nDrag an end to move it · Delete removes · right-click for color")

    def shape(self):
        stroker = QPainterPathStroker()
        stroker.setWidth(9)
        return stroker.createStroke(self.path())

    def paint(self, painter, _option, _widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(self.wire.color)
        outline = QColor("#7aa7ff") if self.isSelected() else color.darker(220)
        painter.setPen(round_pen(outline, 6.5 if self.isSelected() else 5.2))
        painter.drawPath(self.path())
        painter.setPen(round_pen(color, 3.4))
        painter.drawPath(self.path())
        painter.setPen(QPen(QColor("#1c1c1c"), 0.8))
        painter.setBrush(color.darker(140))
        for point in self.endpoints():
            painter.drawRect(QRectF(point.x() - 3.4, point.y() - 3.4, 6.8, 6.8))

    def contextMenuEvent(self, event):
        menu = QMenu()
        colors = menu.addMenu("Color")
        for name, value in WIRE_COLORS.items():
            colors.addAction(name, lambda value=value: self.wiring_scene.recolor_wire(self.wire.id, value))
        menu.addAction("Delete", lambda: self.wiring_scene.delete_wire(self.wire.id))
        menu.exec(event.screenPos())


def wire_path(a, b):
    path = QPainterPath(a)
    delta = b - a
    length = math.hypot(delta.x(), delta.y())
    if length < 1:
        path.lineTo(b)
        return path
    normal = QPointF(-delta.y() / length, delta.x() / length)
    if normal.y() > 0:
        normal = -normal
    bow = normal * (0.0 if length < 3.5 * G else min(70.0, (length - 3.5 * G) * 0.2))
    path.cubicTo(a + delta / 3 + bow, a + delta * 2 / 3 + bow, b)
    return path


class WiringScene(QGraphicsScene):
    circuit_edited = Signal()
    part_interacted = Signal(str)

    def __init__(self, circuit, parent=None):
        super().__init__(parent)
        self.circuit = circuit
        self.breadboard = BreadboardItem(circuit.columns)
        self.addItem(self.breadboard)
        self.pi = PiItem()
        self.addItem(self.pi)
        self.part_items = {}
        self.wire_items = {}
        self.setSceneRect(QRectF(-1600, -1400, 3600 + circuit.columns * G, 3400))
        self.setBackgroundBrush(QColor("#111826"))

    # Model ↔ items

    def rebuild(self):
        for item in [*self.part_items.values(), *self.wire_items.values()]:
            self.removeItem(item)
            item.deleteLater() if isinstance(item, QGraphicsObject) else None
        self.part_items.clear()
        self.wire_items.clear()
        for part in self.circuit.parts.values():
            self._add_part_item(part)
        for wire in self.circuit.wires.values():
            self._add_wire_item(wire)

    def _add_part_item(self, part):
        item = PartItem(part)
        item.edited.connect(self._part_edited)
        item.interacted.connect(self.part_interacted)
        item.remove_requested.connect(self.delete_part)
        self.addItem(item)
        self.part_items[part.id] = item
        return item

    def _add_wire_item(self, wire):
        item = WireItem(wire, self)
        self.addItem(item)
        self.wire_items[wire.id] = item
        return item

    def add_part(self, kind, x, y, props=None):
        part = self.circuit.add_part(kind, x, y, props=props)
        item = self._add_part_item(part)
        self.clearSelection()
        item.setSelected(True)
        self.circuit_edited.emit()
        return item

    def add_wire(self, a, b, color):
        wire = self.circuit.add_wire(a, b, color)
        self._add_wire_item(wire)
        self.circuit_edited.emit()

    def delete_part(self, part_id):
        item = self.part_items.pop(part_id, None)
        if item is None:
            return
        self.removeItem(item)
        item.deleteLater()
        self.circuit.remove_part(part_id)
        for wire_id in [key for key in self.wire_items if key not in self.circuit.wires]:
            self.removeItem(self.wire_items.pop(wire_id))
        self.circuit_edited.emit()

    def delete_wire(self, wire_id):
        if item := self.wire_items.pop(wire_id, None):
            self.removeItem(item)
            self.circuit.wires.pop(wire_id, None)
            self.circuit_edited.emit()

    def recolor_wire(self, wire_id, color):
        self.circuit.wires[wire_id].color = color
        self.wire_items[wire_id].update()
        self.circuit_edited.emit()

    def delete_selected(self):
        for item in self.selectedItems():
            if isinstance(item, PartItem):
                self.delete_part(item.part.id)
            elif isinstance(item, WireItem):
                self.delete_wire(item.wire.id)

    def rotate_selected(self):
        for item in self.selectedItems():
            if isinstance(item, PartItem):
                item.rotate()

    def _part_edited(self, part_id):
        for item in self.part_items.values():
            item.sync_from_model()
        self._update_wires()
        self.circuit_edited.emit()

    def part_moved(self, item):
        prefix = f"leg:{item.part.id}:"
        for wire_item in self.wire_items.values():
            if wire_item.wire.a.startswith(prefix) or wire_item.wire.b.startswith(prefix):
                wire_item.update_path()

    def _update_wires(self):
        for item in self.wire_items.values():
            item.update_path()

    # Terminals

    def terminal_point(self, terminal):
        kind, _, rest = terminal.partition(":")
        if kind == "pin":
            return header_point(int(rest))
        if kind == "hole":
            return grid_point(*parse_hole(terminal))
        part_id, _, index = rest.rpartition(":")
        item = self.part_items.get(part_id)
        if item is None:
            return QPointF()
        _, dx, dy = item.part.spec.legs[int(index)]
        return item.mapToScene(QPointF(dx * G, dy * G))

    def terminal_name(self, terminal):
        kind, _, rest = terminal.partition(":")
        if kind == "pin":
            return pin_description(int(rest))
        if kind == "hole":
            return f"Hole {hole_label(*parse_hole(terminal))}"
        part_id, _, index = rest.rpartition(":")
        part = self.circuit.parts.get(part_id)
        if part is None:
            return terminal
        return f"{self.circuit.describe(part)} · {part.spec.legs[int(index)][0]} leg"

    def terminal_at(self, point, radius=7.5):
        best, best_distance = None, radius
        for physical in range(1, 41):
            distance = _distance(header_point(physical), point)
            if distance < best_distance:
                best, best_distance = f"pin:{physical}", distance
        if best:
            return best
        for item in self.part_items.values():
            for index, (_, dx, dy) in enumerate(item.part.spec.legs):
                if self.circuit.leg_hole(item.part, index):
                    continue
                distance = _distance(item.mapToScene(QPointF(dx * G, dy * G)), point)
                if distance < best_distance:
                    best, best_distance = f"leg:{item.part.id}:{index}", distance
        if best:
            return best
        x, y = round(point.x() / G), round(point.y() / G)
        if is_hole(x, y, self.circuit.columns) and _distance(grid_point(x, y), point) < radius:
            return hole_terminal(x, y)
        return None

    def wire_end_at(self, point, radius=6.0):
        for wire_id, item in reversed(list(self.wire_items.items())):
            a, b = item.endpoints()
            if _distance(a, point) < radius:
                return wire_id, "a"
            if _distance(b, point) < radius:
                return wire_id, "b"
        return None

    # Visual state

    def refresh_displays(self, board):
        for item in self.part_items.values():
            if item.display is not None:
                _refresh_display(item, board)

    def show_state(self, board):
        state = board.state
        solution = state.solution
        pin_states = {physical: board.physical_state(physical) for physical in range(1, 41)}
        if pin_states != self.pi.pin_states:
            self.pi.pin_states = pin_states
            self.pi.update()
        for item in self.part_items.values():
            part = item.part
            visual = {"unplugged": {i for i in range(len(part.spec.legs)) if not self.circuit.leg_hole(part, i)}}
            if part.kind == "led":
                visual["brightness"] = [solution_led(state, part.id, 0)]
            elif part.kind == "rgb_led":
                visual["brightness"] = [solution_led(state, part.id, channel) for channel in range(3)]
            elif part.kind in ("buzzer", "passive_buzzer"):
                visual["sounding"] = part.id in state.tones
            elif part.kind == "pir":
                visual["powered"] = solution.powered.get(part.id, False)
            elif part.kind == "ir":
                visual["flash"] = item.visual.get("flash", False)
            elif part.kind == "seven_segment":
                _refresh_display(item, board)
            elif part.kind == "lcd" and item.lcd is not None:
                component = board.components.get(part.id)
                if component is None:
                    item.lcd.device = None
                    item.lcd.blink.stop()
                    item.lcd.update()
                else:
                    item.lcd.refresh(board.i2c_device(component))
            if visual != item.visual:
                item.visual = visual
                item.update()


def _refresh_display(item, board):
    part = item.part
    item.display.refresh(board.display_segments(part.id) if part.id in board.components else (0, 0, 0, 0))


def solution_led(state, part_id, channel):
    from .circuit import led_brightness
    return led_brightness(state.diode_amps.get((part_id, channel), 0.0))


def _distance(a, b):
    return math.hypot(a.x() - b.x(), a.y() - b.y())


class WiringView(QGraphicsView):
    hover_info = Signal(str)
    fit_requested = Signal()

    def __init__(self, scene, wire_color, describe_terminal):
        super().__init__(scene)
        self.wiring_scene = scene
        self.wire_color = wire_color
        self.describe_terminal = describe_terminal
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.SmartViewportUpdate)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.drag = None          # ("new", start terminal) or ("move", wire_id, end)
        self.preview = None
        self.hover = None
        self.highlight = ()
        self._panning = None

    # Wires

    def mousePressEvent(self, event):
        point = self.mapToScene(event.position().toPoint())
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if event.button() == Qt.MouseButton.LeftButton:
            if end := self.wiring_scene.wire_end_at(point):
                self.drag = ("move", *end)
                return
            item = self.itemAt(event.position().toPoint())
            while item is not None and not isinstance(item, (PartItem, WireItem)):
                item = item.parentItem()
            if item is None and (terminal := self.wiring_scene.terminal_at(point)):
                self.drag = ("new", terminal)
                self.preview = QGraphicsPathItem()
                self.preview.setZValue(20)
                color = QColor(self._color_for(terminal))
                self.preview.setPen(round_pen(color, 3.4))
                self.wiring_scene.addItem(self.preview)
                self._update_preview(point)
                return
        super().mousePressEvent(event)

    def _color_for(self, terminal):
        if terminal.startswith("pin:"):
            physical = int(terminal[4:])
            if physical in POWER_PINS:
                return WIRE_COLORS["Red"]
            if physical in GROUND_PINS:
                return WIRE_COLORS["Black"]
        return self.wire_color()

    def _update_preview(self, point):
        start = self.wiring_scene.terminal_point(self.drag[1])
        target = self.wiring_scene.terminal_at(point)
        end = self.wiring_scene.terminal_point(target) if target else point
        self.preview.setPath(wire_path(start, end))

    def mouseMoveEvent(self, event):
        point = self.mapToScene(event.position().toPoint())
        if self._panning is not None:
            delta = event.position() - self._panning
            self._panning = event.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(delta.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(delta.y()))
            return
        self._set_hover(self.wiring_scene.terminal_at(point))
        if self.drag and self.drag[0] == "new":
            self._update_preview(point)
            return
        if self.drag and self.drag[0] == "move":
            _, wire_id, end = self.drag
            item = self.wiring_scene.wire_items[wire_id]
            target = self.wiring_scene.terminal_at(point)
            item.override[end] = self.wiring_scene.terminal_point(target) if target else point
            item.update_path()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        point = self.mapToScene(event.position().toPoint())
        if self._panning is not None and event.button() == Qt.MouseButton.MiddleButton:
            self._panning = None
            self.unsetCursor()
            return
        if self.drag and event.button() == Qt.MouseButton.LeftButton:
            drag, self.drag = self.drag, None
            target = self.wiring_scene.terminal_at(point)
            if drag[0] == "new":
                self.wiring_scene.removeItem(self.preview)
                self.preview = None
                if target and target != drag[1]:
                    self.wiring_scene.add_wire(drag[1], target, self._color_for(drag[1]))
            else:
                _, wire_id, end = drag
                item = self.wiring_scene.wire_items[wire_id]
                item.override.clear()
                wire = item.wire
                other = wire.b if end == "a" else wire.a
                if target and target != other and target != getattr(wire, end):
                    setattr(wire, end, target)
                    self.wiring_scene.circuit_edited.emit()
                elif target is None and _distance(point, self.wiring_scene.terminal_point(getattr(wire, end))) < 4:
                    self.wiring_scene.clearSelection()
                    item.setSelected(True)
                item.update_path()
            return
        super().mouseReleaseEvent(event)

    def _set_hover(self, terminal):
        if terminal == self.hover:
            return
        self.hover = terminal
        self.hover_info.emit(self.describe_terminal(terminal) if terminal else "")
        self.viewport().update()

    def set_highlight(self, terminals):
        self.highlight = tuple(terminals)
        self.viewport().update()

    def drawForeground(self, painter, _rect):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.hover:
            painter.setPen(QPen(QColor("#7fe4b2"), 1.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for terminal in self.highlight:
                painter.drawEllipse(self.wiring_scene.terminal_point(terminal), 5.5, 5.5)
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.drawEllipse(self.wiring_scene.terminal_point(self.hover), 7, 7)

    def leaveEvent(self, event):
        self._set_hover(None)
        super().leaveEvent(event)

    # Zoom and keys

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
            scale = self.transform().m11() * factor
            if 0.35 < scale < 4:
                self.scale(factor, factor)
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.wiring_scene.delete_selected()
            return
        if event.key() == Qt.Key.Key_R:
            self.wiring_scene.rotate_selected()
            return
        if event.key() == Qt.Key.Key_F:
            self.fit_requested.emit()
            return
        if event.key() == Qt.Key.Key_Escape and self.drag:
            self.drag = None
            if self.preview:
                self.wiring_scene.removeItem(self.preview)
                self.preview = None
            for item in self.wiring_scene.wire_items.values():
                item.override.clear()
                item.update_path()
            return
        super().keyPressEvent(event)

    # Palette drops

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(PART_MIME):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, event):
        if not event.mimeData().hasFormat(PART_MIME):
            super().dropEvent(event)
            return
        data = json.loads(bytes(event.mimeData().data(PART_MIME)).decode("utf-8"))
        point = self.mapToScene(event.position().toPoint())
        self.wiring_scene.add_part(data["kind"], round(point.x() / G), round(point.y() / G), data.get("props"))
        event.acceptProposedAction()
        self.setFocus()
