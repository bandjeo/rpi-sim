"""Breadboard circuit model and a small DC solver, independent of the desktop interface.

Every connection point is a *terminal*:

* ``pin:N`` is physical header pin N of the Raspberry Pi 4.
* ``hole:X:Y`` is a breadboard hole on the 0.1" grid.
* ``leg:PART:I`` is leg I of a part that is not plugged into a hole.

Wires join terminals ideally, breadboard strips join their holes, and parts add
resistors, diodes, switches and sources between their legs. ``Circuit.solve``
runs nodal analysis on the resulting nets.
"""

import copy
import json
import math
from dataclasses import dataclass, field
from itertools import count

from rpi_sim_client.gpio import BOARD_TO_BCM

BREADBOARD_COLUMNS = 46
ROW_Y = {"a": 3, "b": 4, "c": 5, "d": 6, "e": 7, "f": 10, "g": 11, "h": 12, "i": 13, "j": 14}
Y_ROW = {y: row for row, y in ROW_Y.items()}
RAIL_Y = {0: ("top", "+"), 1: ("top", "-"), 16: ("bottom", "+"), 17: ("bottom", "-")}

POWER_PINS = {1: "3V3", 17: "3V3", 2: "5V", 4: "5V"}
GROUND_PINS = (6, 9, 14, 20, 25, 30, 34, 39)
PIN_FUNCTIONS = {
    3: "SDA1", 5: "SCL1", 7: "GPCLK0", 8: "TXD", 10: "RXD", 12: "PWM0", 19: "MOSI", 21: "MISO",
    23: "SCLK", 24: "CE0", 26: "CE1", 27: "ID_SD", 28: "ID_SC", 32: "PWM0", 33: "PWM1", 35: "PWM1",
}

GPIO_VOLTS = 3.3
GPIO_OHMS = 33.0
GPIO_SAFE_AMPS = 0.016
PULL_OHMS = 50_000.0
I2C_PULL_OHMS = 1_800.0
RAIL_OHMS = 0.05
SHORT_AMPS = 0.5
LEAK_SIEMENS = 1e-12
HIGH_THRESHOLD = 1.65
LED_SERIES_OHMS = 15.0
LED_MAX_AMPS = 0.030

LED_COLORS = {
    "red": ("#ff3b30", 1.8), "yellow": ("#ffd60a", 2.0), "green": ("#30d158", 2.1),
    "blue": ("#2f7bff", 2.8), "white": ("#f4f7ff", 2.8),
}
RGB_CHANNELS = (("red", 1.9, 0), ("green", 2.6, 2), ("blue", 2.7, 3))


def pin_label(physical):
    if physical in POWER_PINS:
        return POWER_PINS[physical]
    if physical in GROUND_PINS:
        return "GND"
    return f"GPIO{BOARD_TO_BCM[physical]}"


def pin_description(physical):
    label = pin_label(physical)
    extra = PIN_FUNCTIONS.get(physical)
    return f"Pin {physical} · {label}" + (f" ({extra})" if extra else "")


@dataclass(frozen=True)
class PartSpec:
    name: str
    legs: tuple
    defaults: dict = field(default_factory=dict)


SEVEN_SEGMENT_LEGS = (
    ("D1", 0, 0), ("A", 1, 0), ("F", 2, 0), ("D2", 3, 0), ("D3", 4, 0), ("B", 5, 0),
    ("E", 0, 3), ("D", 1, 3), ("DP", 2, 3), ("C", 3, 3), ("G", 4, 3), ("D4", 5, 3),
)  # The pin rows sit 0.3" apart, so the display straddles the breadboard's centre gap.
SEGMENT_ORDER = ("A", "B", "C", "D", "E", "F", "G", "DP")
DIGIT_ORDER = ("D1", "D2", "D3", "D4")

PART_SPECS = {
    "resistor": PartSpec("Resistor", (("1", 0, 0), ("2", 4, 0)), {"ohms": 220}),
    "led": PartSpec("LED", (("anode +", 0, 0), ("cathode −", 1, 0)), {"color": "red"}),
    "rgb_led": PartSpec("RGB LED", (("red", 0, 0), ("common", 1, 0), ("green", 2, 0), ("blue", 3, 0)),
                        {"common": "anode"}),
    "button": PartSpec("Push button", (("1a", 0, 0), ("2a", 2, 0), ("1b", 0, 3), ("2b", 2, 3))),
    "buzzer": PartSpec("Active buzzer", (("+", 0, 0), ("−", 3, 0))),
    "passive_buzzer": PartSpec("Passive buzzer", (("+", 0, 0), ("−", 3, 0))),
    "seven_segment": PartSpec("4-digit 7-segment display", SEVEN_SEGMENT_LEGS, {"common": "cathode"}),
    "pir": PartSpec("PIR motion sensor", (("VCC", 0, 0), ("OUT", 1, 0), ("GND", 2, 0))),
    # Keyes-style modules as used in class: S, +, − with the pull-up resistor on the board.
    "dht11": PartSpec("DHT11 sensor", (("DATA", 0, 0), ("VCC", 1, 0), ("GND", 2, 0)),
                      {"temperature": 24.0, "humidity": 50}),
    "ultrasonic": PartSpec("HC-SR04 ultrasonic sensor",
                           (("VCC", 0, 0), ("TRIG", 1, 0), ("ECHO", 2, 0), ("GND", 3, 0)),
                           {"distance": 50.0, "no_echo": False}),
    "ir": PartSpec("IR receiver", (("OUT", 0, 0), ("VCC", 1, 0), ("GND", 2, 0))),
    # A membrane keypad's ribbon: R1–R4, then C1–C4. A pressed key joins its row and column lines.
    "keypad": PartSpec("4×4 membrane keypad", tuple((name, index, 0) for index, name in
                                                    enumerate(("R1", "R2", "R3", "R4", "C1", "C2", "C3", "C4")))),
    "lcd": PartSpec("LCD1602 (I²C)", (("GND", 0, 0), ("VCC", 0, 1), ("SDA", 0, 2), ("SCL", 0, 3)),
                    {"address": 0x27}),
    "mpu6050": PartSpec("MPU6050 (GY-521)",
                        tuple((name, index, 0) for index, name in
                              enumerate(("VCC", "GND", "SCL", "SDA", "XDA", "XCL", "AD0", "INT")))
                        , {"acceleration": [0.0, 0.0, 1.0], "rotation": [0.0, 0.0, 0.0]}),
}
# Supply legs, minimum supply voltage and idle supply current (as a resistance) of powered modules.
MODULES = {
    "pir": (0, 2, 3.0, 20_000.0), "lcd": (1, 0, 3.0, 1_000.0), "mpu6050": (0, 1, 3.0, 10_000.0),
    "dht11": (1, 2, 3.0, 20_000.0), "ultrasonic": (0, 3, 4.5, 2_000.0), "ir": (1, 2, 2.7, 20_000.0),
}
I2C_LEGS = {"lcd": (2, 3), "mpu6050": (3, 2)}  # SDA, SCL


def leg_index(kind, name):
    return next(index for index, leg in enumerate(PART_SPECS[kind].legs) if leg[0] == name)


@dataclass
class Part:
    id: str
    kind: str
    x: int
    y: int
    rotation: int = 0
    props: dict = field(default_factory=dict)
    # Runtime state, not saved.
    pressed: bool = False
    active: bool = False
    keys: set = field(default_factory=set)  # (row, column) of each keypad key held down

    def __post_init__(self):
        if self.kind not in PART_SPECS:
            raise ValueError(f"Unknown part type {self.kind!r}")
        self.rotation %= 4
        self.props = {**copy.deepcopy(PART_SPECS[self.kind].defaults), **self.props}

    @property
    def spec(self):
        return PART_SPECS[self.kind]

    def leg_offsets(self):
        offsets = []
        for _, dx, dy in self.spec.legs:
            for _ in range(self.rotation):
                dx, dy = -dy, dx
            offsets.append((dx, dy))
        return offsets

    def leg_positions(self):
        return [(self.x + dx, self.y + dy) for dx, dy in self.leg_offsets()]

    def to_json(self):
        return {"id": self.id, "kind": self.kind, "x": self.x, "y": self.y,
                "rotation": self.rotation, "props": dict(self.props)}


@dataclass
class Wire:
    id: str
    a: str
    b: str
    color: str = "#f2c94c"

    def to_json(self):
        return {"id": self.id, "a": self.a, "b": self.b, "color": self.color}


def is_hole(x, y, columns=BREADBOARD_COLUMNS):
    if y in ROW_Y.values():
        return 0 <= x < columns
    if y in RAIL_Y:
        return 1 <= x < columns - 1 and (x - 1) % 6 != 5
    return False


def hole_label(x, y):
    if y in Y_ROW:
        return f"{Y_ROW[y]}{x + 1}"
    side, sign = RAIL_Y[y]
    return f"{side} {sign} rail"


def strip_key(x, y):
    if y in RAIL_Y:
        side, sign = RAIL_Y[y]
        return f"rail:{side}{sign}"
    return f"strip:{x}:{'top' if y < 9 else 'bottom'}"


def hole_terminal(x, y):
    return f"hole:{x}:{y}"


def parse_hole(terminal):
    _, x, y = terminal.split(":")
    return int(x), int(y)


class UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, item):
        parent = self.parent.setdefault(item, item)
        if parent != item:
            parent = self.parent[item] = self.find(parent)
        return parent

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


@dataclass
class Drive:
    """What the Pi does to one GPIO pin: ``mode`` is "out", "in" or None."""
    mode: str | None = None
    level: int = 0
    pull: str | None = None


@dataclass
class Warning_:
    severity: str
    text: str


@dataclass
class Solution:
    nets: object
    voltages: dict
    floating: set
    diode_amps: dict
    buzzer_amps: dict
    source_amps: dict
    powered: dict
    supply: dict
    bus_connected: dict
    signal_edges: dict
    power_nets: set
    warnings: list

    def net(self, terminal):
        """Return the net of ``terminal`` without adding unknown terminals to the netlist."""
        parents = self.nets.parent
        if terminal.startswith("hole:") and terminal not in parents:
            terminal = strip_key(*parse_hole(terminal))
        return self.nets.find(terminal) if terminal in parents else terminal

    def voltage(self, terminal):
        net = self.net(terminal)
        if net in self.floating:
            return None
        return self.voltages.get(net)

    def pin_level(self, physical):
        volts = self.voltage(f"pin:{physical}")
        return int(volts is not None and volts > HIGH_THRESHOLD)

    def pin_floating(self, physical):
        return self.net(f"pin:{physical}") in self.floating

    def led_brightness(self, part_id, channel=0):
        return led_brightness(self.diode_amps.get((part_id, channel), 0.0))

    def gpio_for(self, terminal):
        """Return the GPIO header pin joined to ``terminal`` by wires or series resistors, or None."""
        start = self.net(terminal)
        if start in self.power_nets:
            return None
        seen, stack = {start}, [start]
        while stack:
            net = stack.pop()
            for neighbour in self.signal_edges.get(net, ()):
                if neighbour not in seen and neighbour not in self.power_nets:
                    seen.add(neighbour)
                    stack.append(neighbour)
        found = [physical for physical in BOARD_TO_BCM if self.net(f"pin:{physical}") in seen]
        found.sort(key=lambda physical: (self.net(f"pin:{physical}") != start, physical))
        return found[0] if found else None


def led_brightness(amps):
    if amps < 1e-4:
        return 0.0
    return min(1.0, math.sqrt(amps / 0.004))


class Circuit:
    def __init__(self, columns=BREADBOARD_COLUMNS):
        self.columns = columns
        self.parts = {}
        self.wires = {}
        self._ids = count(1)

    # Editing

    def new_id(self, prefix):
        while True:
            candidate = f"{prefix}{next(self._ids)}"
            if candidate not in self.parts and candidate not in self.wires:
                return candidate

    def add_part(self, kind, x, y, rotation=0, props=None, part_id=None):
        part = Part(part_id or self.new_id(kind), kind, x, y, rotation, dict(props or {}))
        self.parts[part.id] = part
        return part

    def remove_part(self, part_id):
        self.parts.pop(part_id, None)
        prefix = f"leg:{part_id}:"
        for wire in [w for w in self.wires.values() if w.a.startswith(prefix) or w.b.startswith(prefix)]:
            del self.wires[wire.id]

    def add_wire(self, a, b, color="#f2c94c", wire_id=None):
        if a == b:
            raise ValueError("A wire needs two different ends")
        wire = Wire(wire_id or self.new_id("wire"), a, b, color)
        self.wires[wire.id] = wire
        return wire

    def clear(self):
        self.parts.clear()
        self.wires.clear()

    def valid_terminal(self, terminal):
        kind, _, rest = terminal.partition(":")
        if kind == "pin":
            return rest.isdigit() and 1 <= int(rest) <= 40
        if kind == "hole":
            try:
                return is_hole(*parse_hole(terminal), self.columns)
            except ValueError:
                return False
        if kind == "leg":
            part_id, _, index = rest.rpartition(":")
            return part_id in self.parts and index.isdigit() and int(index) < len(self.parts[part_id].spec.legs)
        return False

    def leg_hole(self, part, index):
        x, y = part.leg_positions()[index]
        return hole_terminal(x, y) if is_hole(x, y, self.columns) else None

    def leg_terminal(self, part, index):
        return self.leg_hole(part, index) or f"leg:{part.id}:{index}"

    # Persistence

    def to_json(self):
        return json.dumps({
            "version": 1, "kind": "rpi-sim-wiring",
            "parts": [part.to_json() for part in self.parts.values()],
            "wires": [wire.to_json() for wire in self.wires.values()],
        }, indent=2) + "\n"

    def load_json(self, contents):
        data = json.loads(contents)
        if not isinstance(data, dict) or data.get("kind") != "rpi-sim-wiring" or data.get("version") != 1:
            raise ValueError("This file is not a wiring project")
        parts, wires = {}, {}
        try:
            for item in data["parts"]:
                part = Part(str(item["id"]), item["kind"], int(item["x"]), int(item["y"]),
                            int(item.get("rotation", 0)), dict(item.get("props", {})))
                parts[part.id] = part
            for item in data["wires"]:
                wire = Wire(str(item["id"]), str(item["a"]), str(item["b"]), str(item.get("color", "#f2c94c")))
                wires[wire.id] = wire
        except (KeyError, TypeError) as error:
            raise ValueError("The wiring project is incomplete") from error
        self.parts, self.wires = parts, wires
        bad = [wire.id for wire in wires.values() if not (self.valid_terminal(wire.a) and self.valid_terminal(wire.b))]
        for wire_id in bad:
            del self.wires[wire_id]

    # Connectivity

    def netlist(self, pressed_override=None):
        nets = UnionFind()
        for physical in range(1, 41):
            nets.find(f"pin:{physical}")
        for physical in GROUND_PINS:
            nets.union("pin:6", f"pin:{physical}")
        nets.union("pin:1", "pin:17")
        nets.union("pin:2", "pin:4")

        def attach(terminal):
            if terminal.startswith("hole:"):
                nets.union(strip_key(*parse_hole(terminal)), terminal)
            return terminal

        for wire in self.wires.values():
            nets.union(attach(wire.a), attach(wire.b))
        for part in self.parts.values():
            for index in range(len(part.spec.legs)):
                leg = f"leg:{part.id}:{index}"
                nets.find(leg)
                if hole := self.leg_hole(part, index):
                    nets.union(attach(hole), leg)
            if part.kind == "button":
                nets.union(f"leg:{part.id}:0", f"leg:{part.id}:2")
                nets.union(f"leg:{part.id}:1", f"leg:{part.id}:3")
                if part.pressed:
                    nets.union(f"leg:{part.id}:0", f"leg:{part.id}:1")
            elif part.kind == "keypad":
                for row, column in part.keys:
                    nets.union(f"leg:{part.id}:{row}", f"leg:{part.id}:{4 + column}")
        return nets

    # Solving

    def solve(self, drives, extra_sources=()):
        """Solve the circuit for ``drives``, a mapping of physical GPIO pin to ``Drive``.

        ``extra_sources`` adds (terminal, volts, ohms, owner) sources, such as a module output.
        """
        nets = self.netlist()
        leg = lambda part, index: nets.find(f"leg:{part.id}:{index}")
        sources = [  # (net, volts, ohms, owner)
            (nets.find("pin:1"), 3.3, RAIL_OHMS, "3V3"),
            (nets.find("pin:2"), 5.0, RAIL_OHMS, "5V"),
            (nets.find("pin:6"), 0.0, RAIL_OHMS, "GND"),
            # The Pi has permanent 1.8 kΩ pull-ups on the I²C pins.
            (nets.find("pin:3"), 3.3, I2C_PULL_OHMS, "pull:3"),
            (nets.find("pin:5"), 3.3, I2C_PULL_OHMS, "pull:5"),
            *((nets.find(terminal), volts, ohms, owner) for terminal, volts, ohms, owner in extra_sources),
        ]
        for physical, drive in drives.items():
            net = nets.find(f"pin:{physical}")
            if drive.mode == "out":
                sources.append((net, GPIO_VOLTS * drive.level, GPIO_OHMS, f"gpio:{physical}"))
            elif drive.mode == "in" and drive.pull in ("up", "down"):
                sources.append((net, GPIO_VOLTS if drive.pull == "up" else 0.0, PULL_OHMS, f"pull:{physical}"))
        resistors, diodes, buzzers, modules, outputs = [], [], [], [], []
        signal_edges = {}
        for part in self.parts.values():
            kind = part.kind
            if kind == "resistor":
                a, b = leg(part, 0), leg(part, 1)
                resistors.append((a, b, max(float(part.props["ohms"]), 0.01)))
                signal_edges.setdefault(a, set()).add(b)
                signal_edges.setdefault(b, set()).add(a)
            elif kind == "led":
                vf = LED_COLORS.get(part.props["color"], LED_COLORS["red"])[1]
                diodes.append(((part.id, 0), leg(part, 0), leg(part, 1), vf, LED_SERIES_OHMS))
            elif kind == "rgb_led":
                anode = part.props.get("common") == "anode"
                for channel, (_, vf, index) in enumerate(RGB_CHANNELS):
                    a, b = (leg(part, 1), leg(part, index)) if anode else (leg(part, index), leg(part, 1))
                    diodes.append(((part.id, channel), a, b, vf, LED_SERIES_OHMS))
            elif kind in ("buzzer", "passive_buzzer"):
                vf, ohms = (0.5, 250.0) if kind == "buzzer" else (0.1, 200.0)
                diodes.append(((part.id, "buzzer"), leg(part, 0), leg(part, 1), vf, ohms))
                buzzers.append(part)
            if kind in MODULES:
                vcc, gnd, _, load = MODULES[kind]
                resistors.append((leg(part, vcc), leg(part, gnd), load))
                modules.append(part)
            if kind in ("dht11", "ir"):  # on-board 10 kΩ pull-up from VCC to the signal pin
                resistors.append((leg(part, 1), leg(part, 0), 10_000.0))
            elif kind == "mpu6050":
                resistors.append((leg(part, 6), leg(part, 1), 4_700.0))
            if kind == "pir":
                outputs.append((part, 1, lambda part: GPIO_VOLTS if part.active else 0.0, 470.0))
            elif kind == "ultrasonic":
                outputs.append((part, 2, lambda part: 0.0, 100.0))

        used = {net for net, *_ in sources}
        for a, b, _ in resistors:
            used.update((a, b))
        for _, a, b, *_ in diodes:
            used.update((a, b))
        for part, index, *_ in outputs:
            used.add(leg(part, index))
        index = {net: position for position, net in enumerate(sorted(used))}

        def supply(part, volts):
            vcc, gnd = MODULES[part.kind][:2]
            return volts[leg(part, vcc)] - volts[leg(part, gnd)]

        on = {key: False for key, *_ in diodes}
        powered = {part.id: False for part in modules}

        def module_sources():
            return [(leg(part, i), level(part), ohms, f"out:{part.id}")
                    for part, i, level, ohms in outputs if powered[part.id]]

        voltages = {}
        for _ in range(40):
            voltages = _nodal(index, sources + module_sources(), resistors, diodes, on)
            changed = False
            for key, a, b, vf, rs in diodes:
                drop = voltages[a] - voltages[b]
                state = drop - vf > (-1e-9 if on[key] else 1e-9)
                if state != on[key]:
                    on[key], changed = state, True
            for part in modules:
                state = supply(part, voltages) >= MODULES[part.kind][2]
                if state != powered[part.id]:
                    powered[part.id], changed = state, True
            if not changed:
                break
        all_sources = sources + module_sources()

        # A net is floating unless a conducting path links it to a source.
        graph = {net: set() for net in index}
        for a, b, _ in resistors:
            graph[a].add(b)
            graph[b].add(a)
        for key, a, b, *_ in diodes:
            if on[key]:
                graph[a].add(b)
                graph[b].add(a)
        driven = {net for net, *_ in all_sources}
        stack = list(driven)
        while stack:
            for neighbour in graph[stack.pop()]:
                if neighbour not in driven:
                    driven.add(neighbour)
                    stack.append(neighbour)
        floating = {net for net in index if net not in driven}
        for terminal in list(nets.parent):
            root = nets.find(terminal)
            if root not in index:
                floating.add(root)

        diode_amps = {
            key: (voltages[a] - voltages[b] - vf) / rs if on[key] else 0.0 for key, a, b, vf, rs in diodes
        }
        source_amps = {owner: (volts - voltages[net]) / ohms for net, volts, ohms, owner in all_sources}
        bus_connected = {
            part.id: (
                powered[part.id]
                and leg(part, I2C_LEGS[part.kind][0]) == nets.find("pin:3")
                and leg(part, I2C_LEGS[part.kind][1]) == nets.find("pin:5")
            ) for part in modules if part.kind in I2C_LEGS
        }
        solution = Solution(
            nets, voltages, floating, diode_amps,
            {part.id: diode_amps[(part.id, "buzzer")] for part in buzzers},
            source_amps, powered, {part.id: supply(part, voltages) for part in modules}, bus_connected,
            signal_edges, {nets.find("pin:1"), nets.find("pin:2"), nets.find("pin:6")}, [],
        )
        solution.warnings = self._warnings(solution, drives)
        return solution

    def _warnings(self, solution, drives):
        warnings = []
        shorted = [rail for rail in ("3V3", "5V") if abs(solution.source_amps[rail]) > SHORT_AMPS]
        if shorted or abs(solution.source_amps["GND"]) > SHORT_AMPS:
            rails = " and ".join(shorted) or "A GPIO"
            warnings.append(Warning_("error", f"Short circuit: {rails} connects almost directly to another "
                                              "supply or to GND. Check the wires on the power pins and rails."))
        for physical in sorted(BOARD_TO_BCM):
            bcm = BOARD_TO_BCM[physical]
            amps = solution.source_amps.get(f"gpio:{physical}")
            if amps is not None and abs(amps) > GPIO_SAFE_AMPS:
                verb = "supplying" if amps > 0 else "sinking"
                warnings.append(Warning_("error", f"GPIO{bcm} (pin {physical}) is {verb} {abs(amps) * 1000:.0f} mA. "
                                                  "Keep a GPIO under 16 mA with a series resistor."))
            volts = solution.voltage(f"pin:{physical}")
            if volts is not None and volts > 3.6:
                warnings.append(Warning_("error", f"GPIO{bcm} (pin {physical}) sees {volts:.1f} V. "
                                                  "More than 3.3 V can damage the Pi."))
            drive = drives.get(physical)
            if drive and drive.mode == "in" and drive.pull is None and solution.pin_floating(physical):
                warnings.append(Warning_("warning", f"GPIO{bcm} (pin {physical}) is a floating input. "
                                                    "Use pull_up_down or add a pull resistor."))
        for part in self.parts.values():
            name = self.describe(part)
            kind = part.kind
            if kind in ("led", "rgb_led"):
                channels = (0,) if kind == "led" else (0, 1, 2)
                if any(solution.diode_amps.get((part.id, c), 0) > LED_MAX_AMPS for c in channels):
                    warnings.append(Warning_("error", f"{name} is overloaded. Add a resistor "
                                                      "(220 Ω–1 kΩ) in series."))
            if kind in MODULES and not solution.powered.get(part.id):
                volts, minimum = solution.supply[part.id], MODULES[kind][2]
                if volts < -0.1:
                    warnings.append(Warning_("error", f"{name} is powered backwards. Swap its VCC and GND."))
                elif volts > 0.1:
                    warnings.append(Warning_("warning", f"{name} gets {volts:.1f} V between VCC and GND. "
                                                        f"It needs at least {minimum:g} V."))
                else:
                    warnings.append(Warning_("info", f"{name} has no power. Connect VCC and GND."))
                continue
            leg = lambda label: self.leg_terminal(part, leg_index(kind, label))
            if kind in I2C_LEGS and not solution.bus_connected.get(part.id):
                warnings.append(Warning_("info", f"{name} is not on the I²C bus. Connect SDA to pin 3 "
                                                 "and SCL to pin 5."))
            elif kind in ("dht11", "ir") and solution.gpio_for(leg("DATA" if kind == "dht11" else "OUT")) is None:
                warnings.append(Warning_("info", f"{name} is powered. Connect its "
                                                 f"{'DATA' if kind == 'dht11' else 'OUT'} pin to a GPIO."))
            elif kind == "ultrasonic":
                missing = [label for label in ("TRIG", "ECHO") if solution.gpio_for(leg(label)) is None]
                if missing:
                    warnings.append(Warning_("info", f"{name} is powered. Connect {' and '.join(missing)} "
                                                     "to GPIO pins."))
            elif kind == "seven_segment":
                connected = sum(solution.gpio_for(self.leg_terminal(part, i)) is not None for i in range(12))
                if connected < 12:
                    warnings.append(Warning_("info", f"{name}: {connected} of 12 pins reach a GPIO. "
                                                     "Connect every segment and digit pin."))
                else:
                    direct = [label for label in SEGMENT_ORDER
                              if solution.net(leg(label)) == solution.net(f"pin:{solution.gpio_for(leg(label))}")]
                    if direct:
                        warnings.append(Warning_("warning", f"{name}: segment {', '.join(direct)} "
                                                            f"{'is' if len(direct) == 1 else 'are'} wired straight to "
                                                            "a GPIO. Put a 100 Ω resistor in each segment line."))
        return warnings

    def describe(self, part):
        name = part.spec.name
        if part.kind == "led":
            name = f"{part.props['color'].capitalize()} LED"
        elif part.kind == "resistor":
            name = f"{format_ohms(part.props['ohms'])} resistor"
        elif part.kind == "mpu6050":
            name = "MPU6050"
        return name


def _nodal(index, sources, resistors, diodes, on):
    n = len(index)
    matrix = [[0.0] * (n + 1) for _ in range(n)]
    for row in range(n):
        matrix[row][row] += LEAK_SIEMENS

    def stamp(a, b, g, emf=0.0):
        i, j = index[a], index[b]
        if i == j:
            return
        matrix[i][i] += g
        matrix[j][j] += g
        matrix[i][j] -= g
        matrix[j][i] -= g
        matrix[i][n] += g * emf
        matrix[j][n] -= g * emf

    for net, volts, ohms, _ in sources:
        i = index[net]
        matrix[i][i] += 1 / ohms
        matrix[i][n] += volts / ohms
    for a, b, ohms in resistors:
        stamp(a, b, 1 / ohms)
    for key, a, b, vf, rs in diodes:
        if on[key]:
            stamp(a, b, 1 / rs, vf)
    solution = _gauss(matrix, n)
    return {net: solution[position] for net, position in index.items()}


def _gauss(matrix, n):
    for column in range(n):
        pivot = max(range(column, n), key=lambda row: abs(matrix[row][column]))
        if matrix[pivot][column] == 0:
            continue
        matrix[column], matrix[pivot] = matrix[pivot], matrix[column]
        head = matrix[column]
        scale = head[column]
        for row in range(column + 1, n):
            factor = matrix[row][column] / scale
            if factor:
                target = matrix[row]
                for k in range(column, n + 1):
                    target[k] -= factor * head[k]
    result = [0.0] * n
    for row in range(n - 1, -1, -1):
        total = matrix[row][n] - sum(matrix[row][k] * result[k] for k in range(row + 1, n))
        result[row] = total / matrix[row][row] if matrix[row][row] else 0.0
    return result


def format_ohms(ohms):
    ohms = float(ohms)
    for limit, suffix in ((1e6, "M"), (1e3, "k")):
        if ohms >= limit:
            value = ohms / limit
            return f"{value:g}{suffix}Ω"
    return f"{ohms:g}Ω"


def resistor_bands(ohms):
    """Return the four colour-code bands (digit, digit, multiplier, 5 % tolerance)."""
    colors = ("#111111", "#7a4a1e", "#d62f2f", "#f28c28", "#f2d22e",
              "#2fae4f", "#2f6fd6", "#8a4fd6", "#8c8c8c", "#f4f4f4")
    ohms = max(int(round(float(ohms))), 10)
    digits = str(ohms)
    first, second = int(digits[0]), int(digits[1])
    exponent = len(digits) - 2
    return colors[first], colors[second], colors[min(exponent, 9)], "#c8a83c"


def example_circuit():
    """The motion-lights exercise: two LEDs, a push button and a PIR sensor."""
    circuit = Circuit()
    red, black = "#e0483e", "#2b2b2b"
    circuit.add_wire("pin:1", hole_terminal(1, 0), red)
    circuit.add_wire("pin:6", hole_terminal(2, 1), black)
    # Motion light on GPIO18 (pin 12): GPIO → LED anode, cathode → 220 Ω → GND.
    circuit.add_wire("pin:12", hole_terminal(4, 3), "#f2c94c")
    circuit.add_part("resistor", 5, 7, props={"ohms": 220})
    circuit.add_part("led", 4, 6, props={"color": "red"})
    circuit.add_wire(hole_terminal(9, 3), hole_terminal(9, 1), black)
    # Manual light on GPIO23 (pin 16).
    circuit.add_wire("pin:16", hole_terminal(14, 3), "#56ccf2")
    circuit.add_part("resistor", 15, 7, props={"ohms": 220})
    circuit.add_part("led", 14, 6, props={"color": "green"})
    circuit.add_wire(hole_terminal(19, 3), hole_terminal(19, 1), black)
    # Push button on GPIO24 (pin 18) to ground.
    circuit.add_part("button", 26, 7)
    circuit.add_wire("pin:18", hole_terminal(26, 3), "#bb6bd9")
    circuit.add_wire(hole_terminal(28, 3), hole_terminal(28, 1), black)
    # PIR sensor (VCC, OUT, GND) on 5 V with its output on GPIO17 (pin 11).
    circuit.add_part("pir", 34, 6)
    circuit.add_wire("pin:2", hole_terminal(34, 3), red)
    circuit.add_wire(hole_terminal(36, 3), hole_terminal(37, 1), black)
    circuit.add_wire("pin:11", hole_terminal(35, 3), "#6fcf97")
    return circuit
