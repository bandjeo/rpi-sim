"""Wiring Lab: wire parts to a virtual Raspberry Pi 4 on a breadboard and run GPIO scripts against them."""

import json
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QIODevice, QMimeData, QSaveFile, QSettings, QTimer, Qt
from PySide6.QtGui import QColor, QDrag, QIcon, QPixmap, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QToolButton,
    QVBoxLayout, QWidget,
)

from rpi_sim_client.gpio import BOARD_TO_BCM
from rpi_sim_client.protocol import HOST

from ..audio import BuzzerAudio
from ..process import ScriptProcess
from ..server import GPIOServer
from ..session import BoardSession
from .board import WiredBoard
from .circuit import LED_COLORS, Circuit, is_hole, pin_label
from .examples import EXAMPLES
from .inspector import PartInspector
from .scene import G, PART_MIME, WIRE_COLORS, WiringScene, WiringView

PROJECT = Path(__file__).resolve().parents[2]
PALETTE = (
    ("Resistor 220 Ω", "resistor", {"ohms": 220}, "#e0c69a"),
    ("Resistor 10 kΩ", "resistor", {"ohms": 10_000}, "#e0c69a"),
    ("Red LED", "led", {"color": "red"}, LED_COLORS["red"][0]),
    ("Green LED", "led", {"color": "green"}, LED_COLORS["green"][0]),
    ("Yellow LED", "led", {"color": "yellow"}, LED_COLORS["yellow"][0]),
    ("Blue LED", "led", {"color": "blue"}, LED_COLORS["blue"][0]),
    ("RGB LED", "rgb_led", {}, "#f4f7ff"),
    ("Push button", "button", {}, "#e04b4b"),
    ("Active buzzer", "buzzer", {}, "#1d1f22"),
    ("Passive buzzer", "passive_buzzer", {}, "#2b5d3a"),
    ("4-digit 7-segment display", "seven_segment", {}, "#ff706b"),
    ("PIR motion sensor", "pir", {}, "#fbfbf7"),
    ("DHT11 temperature/humidity", "dht11", {}, "#3f86e8"),
    ("HC-SR04 ultrasonic", "ultrasonic", {}, "#c9ced4"),
    ("IR receiver", "ir", {}, "#c08cff"),
    ("4×4 membrane keypad", "keypad", {}, "#1f6fe0"),
    ("LCD1602 (I²C)", "lcd", {"address": 0x27}, "#1d4fb8"),
    ("MPU6050 gyro (I²C)", "mpu6050", {}, "#283593"),
)
STYLE = """
QListWidget#palette, QListWidget#warnings {
    background: #111826;
    border: 1px solid #2c394e;
    border-radius: 6px;
    padding: 4px;
}
QListWidget#palette::item {
    padding: 6px 4px;
    border-radius: 4px;
}
QListWidget#palette::item:hover, QListWidget#palette::item:selected {
    background: #27364d;
    color: #e5edf9;
}
QListWidget#warnings::item {
    padding: 5px 2px;
    border-bottom: 1px solid #1f2a3c;
}
QGraphicsView {
    background: #111826;
    border: none;
}
"""
SEVERITY = {"error": ("●", "#ff7b72"), "warning": ("●", "#f2c94c"), "info": ("●", "#8fb3ff")}


class PartPalette(QListWidget):
    def __init__(self, add_part):
        super().__init__()
        self.add_part = add_part
        self.setDragEnabled(True)
        self.setObjectName("palette")
        for label, kind, props, color in PALETTE:
            pixmap = QPixmap(14, 14)
            pixmap.fill(QColor(color))
            item = QListWidgetItem(QIcon(pixmap), label)
            item.setData(Qt.ItemDataRole.UserRole, {"kind": kind, "props": props})
            item.setToolTip("Drag onto the breadboard, or double-click to add")
            self.addItem(item)
        self.itemDoubleClicked.connect(lambda item: self.add_part(item.data(Qt.ItemDataRole.UserRole)))

    def startDrag(self, _actions):
        item = self.currentItem()
        if item is None:
            return
        mime = QMimeData()
        mime.setData(PART_MIME, QByteArray(json.dumps(item.data(Qt.ItemDataRole.UserRole)).encode("utf-8")))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(item.icon().pixmap(18, 18))
        drag.exec(Qt.DropAction.CopyAction)


class WiringWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("RPi Simulator · Wiring Lab")
        self.resize(1440, 900)
        self.setMinimumSize(1000, 640)
        self.python = sys.executable
        self.settings = QSettings(
            QSettings.Format.IniFormat, QSettings.Scope.UserScope, "rpi-sim", "RPi Simulator", self
        )
        self.project_path = None
        self._warning_rows = None
        self.circuit = Circuit()
        self.refresh_timer = QTimer(self, singleShot=True, interval=16)
        self.refresh_timer.timeout.connect(self._show_state)
        self.lcd_timer = QTimer(self, singleShot=True, interval=16)
        self.lcd_timer.timeout.connect(self._show_state)
        self.display_timer = QTimer(self, interval=33)
        self.display_timer.timeout.connect(lambda: self.scene.refresh_displays(self.board))
        self.audio = BuzzerAudio(self)
        self.audio.failed.connect(lambda message: self._append_console(f"\n[Buzzer: {message}]\n"))
        self.board = WiredBoard(
            self.circuit, self._schedule_refresh, self._send_edge,
            lambda _id: self.lcd_timer.isActive() or self.lcd_timer.start(), self._send_pulses,
        )
        self.session = BoardSession(self.board)
        self.runner = ScriptProcess(self.session, self)
        self.runner.console_output.connect(self._append_console)
        self.runner.status_changed.connect(self._show_run_status)
        self.server = GPIOServer(self.session, self)
        self.server.connection_changed.connect(self._show_external_status)

        self.scene = WiringScene(self.circuit, self)
        self.scene.circuit_edited.connect(self._circuit_edited)
        self.scene.part_interacted.connect(lambda _id: self.board.refresh())
        self.scene.selectionChanged.connect(self._show_selection)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        root.addLayout(self._header())
        root.addWidget(self._script_bar())
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(self._palette_panel())
        split.addWidget(self._board_panel())
        split.addWidget(self._side_panel())
        split.setSizes([210, 860, 340])
        split.setStretchFactor(1, 1)
        root.addWidget(split, 1)

        self._restore()
        self.script.editingFinished.connect(self._remember)
        self._show_run_status("Idle")
        if self.server.start():
            self.connection_label.setText(f"{HOST}:{self.server.listener.serverPort()}")
            self.connection_label.setToolTip("Address for Python scripts run outside this app")
        else:
            self.connection_label.setText("External connection unavailable")
            self.connection_label.setToolTip(
                f"{self.server.error}\nThe main simulator window may be using the port. "
                "Scripts started with Run still work."
            )
        QTimer.singleShot(0, self._fit_view)

    # Layout

    def _header(self):
        header = QHBoxLayout()
        title = QLabel("Wiring Lab")
        title.setObjectName("title")
        header.addWidget(title)
        subtitle = QLabel("Raspberry Pi 4 · breadboard")
        subtitle.setObjectName("muted")
        header.addWidget(subtitle, 1, Qt.AlignmentFlag.AlignBottom)
        self.connection_label = QLabel()
        self.connection_label.setObjectName("muted")
        header.addWidget(self.connection_label)
        self.example_button = QToolButton()
        self.example_button.setText("Examples")
        self.example_button.setToolTip("Wire a bundled exercise and select its script")
        examples = QMenu(self.example_button)
        for index, (title, script, _) in enumerate(EXAMPLES):
            examples.addAction(f"{title}  ·  {Path(script).name}", lambda index=index: self._load_example(index))
        self.example_button.setMenu(examples)
        self.example_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        header.addWidget(self.example_button)
        self.project_button = QToolButton()
        self.project_button.setText("Project")
        menu = QMenu(self.project_button)
        menu.addAction("New (empty breadboard)", self._new_project)
        menu.addAction("Open…", self._open_project)
        menu.addAction("Save…", self._save_project)
        self.project_button.setMenu(menu)
        self.project_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        header.addWidget(self.project_button)
        return header

    def _script_bar(self):
        bar = QFrame()
        bar.setObjectName("scriptBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 10, 12, 10)
        label = QLabel("Script")
        row.addWidget(label)
        self.script = QLineEdit()
        self.script.setPlaceholderText("Path to a Python script")
        self.script.setAccessibleName("Python script path")
        label.setBuddy(self.script)
        self.script.returnPressed.connect(self._run_script)
        row.addWidget(self.script, 1)
        self.browse_button = QPushButton("Browse…")
        self.browse_button.clicked.connect(self._browse_script)
        row.addWidget(self.browse_button)
        self.python_button = QPushButton("Python…")
        self.python_button.setToolTip(self.python)
        self.python_button.clicked.connect(self._select_python)
        row.addWidget(self.python_button)
        self.run_button = QPushButton("Run")
        self.run_button.setObjectName("primary")
        self.run_button.clicked.connect(self._run_script)
        row.addWidget(self.run_button)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.runner.stop)
        row.addWidget(self.stop_button)
        return bar

    def _palette_panel(self):
        panel = QFrame()
        panel.setObjectName("panel")
        panel.setMinimumWidth(190)
        box = QVBoxLayout(panel)
        box.setContentsMargins(12, 12, 12, 12)
        title = QLabel("Parts")
        title.setObjectName("sectionTitle")
        box.addWidget(title)
        self.palette = PartPalette(self._add_palette_part)
        box.addWidget(self.palette, 1)
        wire_title = QLabel("Wire color")
        wire_title.setObjectName("sectionTitle")
        box.addWidget(wire_title)
        self.wire_color = QComboBox()
        for name, value in WIRE_COLORS.items():
            pixmap = QPixmap(12, 12)
            pixmap.fill(QColor(value))
            self.wire_color.addItem(QIcon(pixmap), name, value)
        self.wire_color.setCurrentText("Yellow")
        box.addWidget(self.wire_color)
        help_text = QLabel(
            "Drag from a header pin or a hole to another to add a jumper wire. Wires from power pins "
            "are red and wires from GND are black.\n\nDrag a part's body to move it, and press R to rotate it. "
            "Click a button's cap or a PIR dome to use it. Press Delete to remove the selection.\n\n"
            "Ctrl+scroll zooms, middle-drag pans and F fits the board in view."
        )
        help_text.setObjectName("muted")
        help_text.setWordWrap(True)
        box.addWidget(help_text)
        return panel

    def _board_panel(self):
        panel = QFrame()
        panel.setObjectName("panel")
        box = QVBoxLayout(panel)
        box.setContentsMargins(6, 6, 6, 6)
        box.setSpacing(4)
        self.view = WiringView(self.scene, lambda: self.wire_color.currentData(), self._describe_terminal)
        self.view.setFrameShape(QFrame.Shape.NoFrame)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.fit_requested.connect(self._fit_view)
        self.view.hover_info.connect(self._show_hover)
        box.addWidget(self.view, 1)
        self.hover_label = QLabel("Hover over a pin or hole to see its net and voltage.")
        self.hover_label.setObjectName("muted")
        self.hover_label.setContentsMargins(8, 2, 8, 2)
        box.addWidget(self.hover_label)
        return panel

    def _side_panel(self):
        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        self.inspector = PartInspector()
        self.inspector.settings_changed.connect(self._settings_changed)
        self.inspector.remote_pressed.connect(self._press_remote)
        split.addWidget(self.inspector)
        check = QFrame()
        check.setObjectName("panel")
        box = QVBoxLayout(check)
        box.setContentsMargins(12, 12, 12, 12)
        title = QLabel("Circuit check")
        title.setObjectName("sectionTitle")
        box.addWidget(title)
        self.warnings = QListWidget()
        self.warnings.setWordWrap(True)
        self.warnings.setObjectName("warnings")
        box.addWidget(self.warnings, 1)
        split.addWidget(check)

        console_panel = QFrame()
        console_panel.setObjectName("consolePanel")
        box = QVBoxLayout(console_panel)
        box.setContentsMargins(12, 12, 12, 12)
        header = QHBoxLayout()
        title = QLabel("Console")
        title.setObjectName("sectionTitle")
        header.addWidget(title, 1)
        self.run_status = QLabel()
        self.run_status.setObjectName("runStatus")
        header.addWidget(self.run_status)
        clear = QPushButton("Clear")
        clear.clicked.connect(lambda: self.console.clear())
        header.addWidget(clear)
        box.addLayout(header)
        self.console = QPlainTextEdit()
        self.console.setObjectName("console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(2500)
        self.console.setPlaceholderText("Script output appears here.")
        box.addWidget(self.console, 1)
        row = QHBoxLayout()
        self.console_input = QLineEdit()
        self.console_input.setPlaceholderText("Send input to the script")
        self.console_input.returnPressed.connect(self._send_console_input)
        row.addWidget(self.console_input, 1)
        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(self._send_console_input)
        row.addWidget(self.send_button)
        box.addLayout(row)
        split.addWidget(console_panel)
        split.setSizes([230, 200, 330])
        return split

    def _fit_view(self):
        bounds = self.scene.breadboard.sceneBoundingRect().united(self.scene.pi.sceneBoundingRect())
        self.view.fitInView(bounds.adjusted(-30, -30, 30, 30), Qt.AspectRatioMode.KeepAspectRatio)

    # Circuit

    def _add_palette_part(self, data):
        center = self.view.mapToScene(self.view.viewport().rect().center())
        x, y = round(center.x() / G), round(center.y() / G)
        self.scene.add_part(data["kind"], max(1, min(40, x)), 6 if data["kind"] != "lcd" else 3, data.get("props"))

    def _circuit_edited(self):
        self.board.refresh()
        self._remember()

    def _schedule_refresh(self):
        if not self.refresh_timer.isActive():
            self.refresh_timer.start()

    def _show_selection(self):
        selected = [item for item in self.scene.selectedItems() if hasattr(item, "part")]
        if len(selected) != 1:
            self.inspector.show_part(None)
            return
        part = selected[0].part
        self.inspector.show_part(part, self.circuit.describe(part), self._attachment(part))

    def _attachment(self, part):
        component = self.board.components.get(part.id)
        solution = self.board.state.solution
        if part.kind not in ("dht11", "ultrasonic", "ir", "mpu6050", "lcd", "seven_segment"):
            return ""
        if component is None:
            return "Not connected yet. See Circuit check for what's missing."
        if component.address is not None:
            return f"On I²C bus 1 at 0x{component.address:02X}."
        if part.kind == "ultrasonic":
            return f"Trigger on GPIO{component.pin}, echo on GPIO{component.echo_pin}."
        if part.kind == "seven_segment":
            return "All 12 pins reach GPIOs."
        supply = solution.supply.get(part.id, 0.0)
        return f"Signal on GPIO{component.pin} · powered at {supply:.1f} V."

    def _settings_changed(self, part_id):
        part = self.circuit.parts.get(part_id)
        if part is None:
            return
        try:
            self.board.apply_settings(part)
        except ValueError as error:
            self.inspector.set_status(str(error))
        if item := self.scene.part_items.get(part_id):
            item.setToolTip(item._tooltip())
            item.update()
        self._remember()

    def _press_remote(self, part_id, key):
        if part_id not in self.board.components:
            self.inspector.set_status("The receiver isn't connected, so nothing receives the signal.")
            return
        self.board.press_remote(part_id, key)
        self.inspector.set_status(f"Sent {key}. {self._attachment(self.circuit.parts[part_id])}")
        if item := self.scene.part_items.get(part_id):
            item.visual["flash"] = True
            item.update()
            QTimer.singleShot(180, lambda: (item.visual.__setitem__("flash", False), item.update()))

    def _show_state(self):
        self.scene.show_state(self.board)
        has_display = any(part.kind == "seven_segment" for part in self.circuit.parts.values())
        if has_display != self.display_timer.isActive():
            self.display_timer.start() if has_display else self.display_timer.stop()
        if self.inspector.part is not None:
            self.inspector.set_status(self._attachment(self.inspector.part))
        self.audio.set_tones(dict(self.board.state.tones))
        self._show_warnings(self.board.state.warnings)
        if self.view.hover:
            self._show_hover(self._describe_terminal(self.view.hover))

    def _show_warnings(self, warnings):
        rows = [(w.severity, w.text) for w in warnings]
        if rows == self._warning_rows:
            return
        self._warning_rows = rows
        self.warnings.clear()
        if not rows:
            item = QListWidgetItem("✓ No problems found.")
            item.setForeground(QColor("#7fe4b2"))
            item.setData(Qt.ItemDataRole.UserRole, None)
            self.warnings.addItem(item)
            return
        order = {"error": 0, "warning": 1, "info": 2}
        for severity, text in sorted(rows, key=lambda row: order[row[0]]):
            symbol, color = SEVERITY[severity]
            item = QListWidgetItem(f"{symbol} {text}")
            item.setForeground(QColor(color))
            item.setData(Qt.ItemDataRole.UserRole, (severity, text))
            self.warnings.addItem(item)

    def _describe_terminal(self, terminal):
        if terminal is None:
            return ""
        solution = self.board.state.solution
        name = self.scene.terminal_name(terminal)
        volts = solution.voltage(terminal)
        reading = "floating (not driven)" if volts is None else f"{volts:.2f} V"
        root = solution.net(terminal)
        members = []
        for physical in range(1, 41):
            if solution.net(f"pin:{physical}") == root:
                label = pin_label(physical)
                if label not in members:
                    members.append(label if physical not in BOARD_TO_BCM else f"{label} (pin {physical})")
        highlight = [f"pin:{p}" for p in range(1, 41) if solution.net(f"pin:{p}") == root]
        for item in self.scene.part_items.values():
            for index in range(len(item.part.spec.legs)):
                leg = self.circuit.leg_terminal(item.part, index)
                if solution.net(leg) == root:
                    highlight.append(leg)
        for wire in self.circuit.wires.values():
            for end in (wire.a, wire.b):
                if solution.net(end) == root:
                    highlight.append(end)
        if terminal.startswith("hole:") or any(t.startswith("hole:") for t in highlight):
            for y in (3, 4, 5, 6, 7, 10, 11, 12, 13, 14, 0, 1, 16, 17):
                for x in range(self.circuit.columns):
                    hole = f"hole:{x}:{y}"
                    if is_hole(x, y, self.circuit.columns) and solution.net(hole) == root:
                        highlight.append(hole)
        self.view.set_highlight(set(highlight))
        joined = f" · connected to {', '.join(members)}" if members and not terminal.startswith("pin:") else ""
        return f"{name} · {reading}{joined}"

    def _show_hover(self, text):
        self.hover_label.setText(text or "Hover over a pin or hole to see its net and voltage.")

    # Projects

    def _replace_circuit(self, source, path=None):
        self.circuit.parts, self.circuit.wires = source.parts, source.wires
        self.project_path = path
        self.scene.rebuild()
        self.board.refresh()
        self._remember()

    def _load_example(self, index=0):
        if self.session.busy:
            return
        _, script, build = EXAMPLES[index]
        self.script.setText(str(PROJECT / script))
        self._replace_circuit(build())

    def _new_project(self):
        self._replace_circuit(Circuit())

    def _open_project(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open wiring project", self.project_path or "", "Wiring projects (*.wiring.json *.json);;All files (*)"
        )
        if not path:
            return
        source = Circuit()
        try:
            source.load_json(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Could not open project", str(error))
            return
        self._replace_circuit(source, path)

    def _save_project(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save wiring project", self.project_path or "circuit.wiring.json", "Wiring projects (*.wiring.json)"
        )
        if not path:
            return
        if not path.endswith(".json"):
            path += ".wiring.json"
        output = QSaveFile(path)
        data = self.circuit.to_json().encode("utf-8")
        if not output.open(QIODevice.OpenModeFlag.WriteOnly) or output.write(data) != len(data) or not output.commit():
            QMessageBox.warning(self, "Could not save project", output.errorString())
            return
        self.project_path = path
        self._remember()

    def _remember(self):
        self.settings.setValue("wiring/project", self.circuit.to_json())
        self.settings.setValue("wiring/projectPath", self.project_path or "")
        self.settings.setValue("wiring/scriptPath", self.script.text())

    def _restore(self):
        snapshot = self.settings.value("wiring/project", "", type=str)
        self.script.setText(self.settings.value("wiring/scriptPath", "", type=str))
        if not snapshot:
            self._load_example()
            return
        source = Circuit()
        try:
            source.load_json(snapshot)
        except ValueError:
            self._load_example()
            return
        self._replace_circuit(source, self.settings.value("wiring/projectPath", "", type=str) or None)

    # Scripts

    def _browse_script(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Python script", self.script.text(), "Python scripts (*.py)")
        if path:
            self.script.setText(path)
            self._remember()

    def _select_python(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Python interpreter", self.python)
        if path:
            self.python = path
            self.python_button.setToolTip(path)

    def _run_script(self):
        if self.session.busy:
            return
        path = Path(self.script.text().strip()).expanduser().absolute()
        if not path.is_file() or path.suffix.lower() != ".py":
            self._append_console("[Choose an existing Python script.]\n")
            return
        self.console.clear()
        self.runner.launch(self.python, path)

    def _send_edge(self, channel, registration):
        self.session.send_edge(channel, registration)

    def _send_pulses(self, pin, pulses, delay):
        self.session.send_pulses(pin, pulses, delay)

    def _show_external_status(self, connected):
        self._show_run_status("External script" if connected else "Idle")

    def _show_run_status(self, status):
        idle = status == "Idle"
        if idle:
            self.audio.stop()
            self._schedule_refresh()
        self.run_status.setText(status)
        self.run_status.setStyleSheet(
            "color: #7fe4b2;" if status in ("Running", "External script") else "color: #a1afc4;"
        )
        for widget in (self.run_button, self.browse_button, self.script, self.python_button,
                       self.example_button, self.project_button):
            widget.setEnabled(idle)
        for widget in (self.stop_button, self.console_input, self.send_button):
            widget.setEnabled(status == "Running")

    def _append_console(self, text):
        scrollbar = self.console.verticalScrollBar()
        at_end = scrollbar.value() == scrollbar.maximum()
        cursor = QTextCursor(self.console.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text)
        if at_end:
            scrollbar.setValue(scrollbar.maximum())

    def _send_console_input(self):
        if self.runner.running:
            line = self.console_input.text()
            self._append_console(line + "\n")
            self.runner.send_console(line)
            self.console_input.clear()

    def closeEvent(self, event):
        self._remember()
        self.settings.sync()
        self.audio.stop()
        self.server.close()
        self.runner.close()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("RPi Simulator Wiring Lab")
    app.setStyle("Fusion")
    app.setStyleSheet(Path(__file__).resolve().parents[1].joinpath("theme.qss").read_text(encoding="utf-8") + STYLE)
    window = WiringWindow()
    window.show()
    return app.exec()
