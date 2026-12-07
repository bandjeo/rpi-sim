"""Side panel with the controls of the selected sensor."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSlider,
    QSpinBox, QVBoxLayout, QWidget,
)

REMOTE_KEYS = (
    (None, "UP", None), ("LEFT", "OK", "RIGHT"), (None, "DOWN", None),
    ("1", "2", "3"), ("4", "5", "6"), ("7", "8", "9"), ("*", "0", "#"),
)


class PartInspector(QFrame):
    settings_changed = Signal(str)
    remote_pressed = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.setObjectName("panel")
        self.part = None
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(12, 12, 12, 12)
        self.layout_.setSpacing(8)
        self.title = QLabel("Selected part")
        self.title.setObjectName("sectionTitle")
        self.layout_.addWidget(self.title)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.layout_.addWidget(self.status)
        self.body = QWidget()
        self.layout_.addWidget(self.body, 1)
        self.show_part(None)

    def show_part(self, part, name="", status=""):
        self.part = part
        self.body.deleteLater()
        self.body = QWidget()
        box = QVBoxLayout(self.body)
        box.setContentsMargins(0, 0, 0, 0)
        self.layout_.addWidget(self.body, 1)
        self.title.setText(name or "Selected part")
        self.set_status(status)
        if part is None:
            self.set_status("Select a sensor to change its readings or use the IR remote. "
                            "Right-click any part for its options.")
            return
        builder = getattr(self, f"_build_{part.kind}", None)
        if builder is None:
            hint = QLabel("Right-click the part for its options.")
            hint.setObjectName("muted")
            box.addWidget(hint)
        else:
            builder(box, part)
        box.addStretch()

    def set_status(self, text):
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def _changed(self):
        self.settings_changed.emit(self.part.id)

    def _spin(self, value, low, high, decimals, suffix, step=1.0):
        spin = QDoubleSpinBox() if decimals else QSpinBox()
        if decimals:
            spin.setDecimals(decimals)
        spin.setRange(low, high)
        spin.setSingleStep(step)
        spin.setSuffix(suffix)
        spin.setValue(value)
        spin.setKeyboardTracking(False)
        return spin

    def _build_dht11(self, box, part):
        form = QFormLayout()
        temperature = self._spin(float(part.props["temperature"]), 0, 50, 1, " °C", 0.5)
        humidity = self._spin(int(part.props["humidity"]), 0, 100, 0, " %")
        temperature.valueChanged.connect(lambda value: self._set("temperature", value))
        humidity.valueChanged.connect(lambda value: self._set("humidity", value))
        form.addRow("Temperature", temperature)
        form.addRow("Humidity", humidity)
        box.addLayout(form)

    def _build_ultrasonic(self, box, part):
        form = QFormLayout()
        distance = self._spin(float(part.props["distance"]), 2, 400, 1, " cm", 1.0)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(2, 400)
        slider.setValue(round(part.props["distance"]))
        slider.valueChanged.connect(lambda value: distance.setValue(value))
        distance.valueChanged.connect(lambda value: self._set("distance", value))
        distance.valueChanged.connect(lambda value: slider.blockSignals(True) or slider.setValue(round(value))
                                      or slider.blockSignals(False))
        no_echo = QCheckBox("No echo (nothing in range)")
        no_echo.setChecked(bool(part.props["no_echo"]))
        no_echo.toggled.connect(lambda value: self._set("no_echo", value))
        form.addRow("Distance", distance)
        box.addLayout(form)
        box.addWidget(slider)
        box.addWidget(no_echo)

    def _build_mpu6050(self, box, part):
        for key, label, unit, limit, step in (
            ("acceleration", "Acceleration", "g", 16, 0.1), ("rotation", "Rotation", "°/s", 2000, 10.0),
        ):
            box.addWidget(QLabel(f"{label} ({unit})"))
            row = QHBoxLayout()
            row.setSpacing(4)
            for axis, value in zip("XYZ", part.props[key]):
                spin = self._spin(float(value), -limit, limit, 1, "", step)
                spin.setAccessibleName(f"{label} {axis} in {unit}")
                spin.valueChanged.connect(
                    lambda value, key=key, index="XYZ".index(axis): self._set_axis(key, index, value)
                )
                row.addWidget(QLabel(axis))
                row.addWidget(spin, 1)
            box.addLayout(row)
        tilt = QHBoxLayout()
        for text, values in (("Flat", (0.0, 0.0, 1.0)), ("Tilt X", (0.7, 0.0, 0.7)), ("Tilt Y", (0.0, 0.7, 0.7))):
            button = QPushButton(text)
            button.clicked.connect(lambda _=False, values=values: self._preset(values))
            tilt.addWidget(button)
        box.addLayout(tilt)

    def _preset(self, values):
        self.part.props["acceleration"] = list(values)
        self._changed()
        self.show_part(self.part, self.title.text(), self.status.text())

    def _build_ir(self, box, part):
        grid = QGridLayout()
        grid.setSpacing(4)
        for row, keys in enumerate(REMOTE_KEYS):
            for column, key in enumerate(keys):
                if key is not None:
                    button = QPushButton(key)
                    button.setAccessibleName(f"Send {key}")
                    button.clicked.connect(lambda _=False, key=key: self.remote_pressed.emit(part.id, key))
                    grid.addWidget(button, row, column)
        box.addLayout(grid)

    def _set(self, key, value):
        self.part.props[key] = value
        self._changed()

    def _set_axis(self, key, index, value):
        values = list(self.part.props[key])
        values[index] = value
        self.part.props[key] = values
        self._changed()
