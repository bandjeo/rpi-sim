"""Pre-wired breadboard circuits for each bundled exercise, laid out like the class wiring diagrams."""

from .circuit import Circuit, example_circuit, hole_terminal as hole

RED, BLACK = "#e0483e", "#2b2b2b"
YELLOW, GREEN, BLUE, ORANGE, PURPLE, WHITE = "#f2c94c", "#6fcf97", "#56ccf2", "#f2994a", "#bb6bd9", "#eeeeee"


def _ground_rail(circuit):
    circuit.add_wire("pin:6", hole(2, 1), BLACK)


def led():
    """GPIO18 → LED anode; the cathode goes through 220 Ω to GND."""
    circuit = Circuit()
    _ground_rail(circuit)
    circuit.add_wire("pin:12", hole(4, 3), YELLOW)
    circuit.add_part("resistor", 5, 7, props={"ohms": 220})
    circuit.add_part("led", 4, 6, props={"color": "red"})
    circuit.add_wire(hole(9, 3), hole(9, 1), BLACK)
    return circuit


def _buzzer(kind, physical):
    """Buzzer + straight to the GPIO, − to GND."""
    circuit = Circuit()
    _ground_rail(circuit)
    circuit.add_wire(f"pin:{physical}", hole(4, 3), YELLOW)
    circuit.add_part(kind, 4, 6)
    circuit.add_wire(hole(7, 3), hole(7, 1), BLACK)
    return circuit


def buzzer():
    return _buzzer("buzzer", 11)


def passive_buzzer():
    return _buzzer("passive_buzzer", 12)


def rgb_led():
    """Common-anode RGB LED: the long leg to 3V3, one 220 Ω resistor per colour across the gap."""
    circuit = Circuit()
    circuit.add_wire("pin:1", hole(1, 0), RED)
    circuit.add_part("rgb_led", 10, 6, props={"common": "anode"})
    circuit.add_wire(hole(11, 3), hole(11, 0), RED)
    for column, physical, color in ((10, 32, RED), (12, 33, GREEN), (13, 35, BLUE)):
        circuit.add_part("resistor", column, 7, rotation=1, props={"ohms": 220})
        circuit.add_wire(f"pin:{physical}", hole(column, 13), color)
    return circuit


def _lcd(circuit, x=4, y=-12):
    """I²C backpack wired straight to the header: GND, VCC (5 V), SDA, SCL."""
    lcd = circuit.add_part("lcd", x, y)
    for physical, index, color in ((9, 0, BLACK), (4, 1, RED), (3, 2, BLUE), (5, 3, GREEN)):
        circuit.add_wire(f"pin:{physical}", f"leg:{lcd.id}:{index}", color)
    return lcd


def _mpu(circuit, x=31, y=-6):
    """GY-521 wired straight to the header: VCC to 3V3, GND, SCL to pin 5, SDA to pin 3."""
    mpu = circuit.add_part("mpu6050", x, y)
    for index, physical, color in ((0, 1, RED), (1, 14, BLACK), (2, 5, GREEN), (3, 3, BLUE)):
        circuit.add_wire(f"pin:{physical}", f"leg:{mpu.id}:{index}", color)
    return mpu


def lcd_clock():
    circuit = Circuit()
    _lcd(circuit)
    return circuit


def gyro():
    circuit = Circuit()
    _mpu(circuit)
    return circuit


def motion_display():
    circuit = Circuit()
    _lcd(circuit)
    _mpu(circuit)
    return circuit


def four_digit(x=20):
    """5461AS across the centre gap. Segment lines get 100 Ω inline; digit lines go straight to the GPIOs.

    Top legs D1 A F D2 D3 B sit in row e, bottom legs E D DP C G D4 in row f.
    """
    circuit = Circuit()
    circuit.add_part("seven_segment", x, 7)
    # (leg column, resistor row, direction, header pin); direction -1 runs the resistor to the left.
    top = ((x + 1, 6, -1, 23), (x + 2, 5, -1, 19), (x + 5, 6, 1, 7))  # A, F, B
    bottom = ((x, 11, -1, 26), (x + 1, 12, -1, 24), (x + 2, 13, -1, 22),  # E, D, DP
              (x + 3, 11, 1, 16), (x + 4, 12, 1, 12))  # C, G
    for (column, row, direction, physical), wire_row in [*((item, 3) for item in top),
                                                         *((item, 14) for item in bottom)]:
        circuit.add_part("resistor", column, row, rotation=0 if direction > 0 else 2, props={"ohms": 100})
        circuit.add_wire(f"pin:{physical}", hole(column + 4 * direction, wire_row), YELLOW)
    for column, physical, row in ((x, 15, 3), (x + 3, 13, 3), (x + 4, 11, 3), (x + 5, 18, 14)):  # D1 D2 D3 D4
        circuit.add_wire(f"pin:{physical}", hole(column, row), BLUE)
    return circuit


def dht11():
    """DHT11 module (S, +, −) on 3V3 with the data line on GPIO17."""
    circuit = Circuit()
    circuit.add_part("dht11", 10, 6)
    circuit.add_wire("pin:11", hole(10, 3), YELLOW)
    circuit.add_wire("pin:1", hole(11, 3), RED)
    circuit.add_wire("pin:6", hole(12, 3), BLACK)
    return circuit


def ultrasonic():
    """HC-SR04 on 5 V. ECHO goes through 330 Ω to GPIO17, with 470 Ω from there to GND."""
    circuit = Circuit()
    circuit.add_part("ultrasonic", 4, 3)  # VCC, TRIG, ECHO, GND in columns 4–7
    circuit.add_wire("pin:2", hole(4, 5), RED)
    circuit.add_wire("pin:7", hole(5, 5), YELLOW)
    circuit.add_part("resistor", 6, 6, props={"ohms": 330})
    circuit.add_wire("pin:11", hole(10, 4), GREEN)
    circuit.add_part("resistor", 10, 7, props={"ohms": 470})
    circuit.add_wire(hole(14, 5), hole(16, 1), BLACK)
    circuit.add_wire(hole(7, 5), hole(17, 1), BLACK)
    circuit.add_wire("pin:39", hole(19, 1), BLACK)
    return circuit


def infrared():
    """IR receiver module (S, +, −) on 3V3 with the signal on GPIO17."""
    circuit = Circuit()
    circuit.add_part("ir", 10, 6)
    circuit.add_wire("pin:11", hole(10, 3), YELLOW)
    circuit.add_wire("pin:1", hole(11, 3), RED)
    circuit.add_wire("pin:6", hole(12, 3), BLACK)
    return circuit


def keypad(x=20):
    """4×4 keypad in row a: R1–R4 to GPIO25, 8, 7, 1 and C1–C4 to GPIO12, 16, 20, 21."""
    circuit = Circuit()
    circuit.add_part("keypad", x, 3)
    for column, physical in enumerate((22, 24, 26, 28, 32, 36, 38, 40)):
        circuit.add_wire(f"pin:{physical}", hole(x + column, 5), YELLOW if column < 4 else BLUE)
    return circuit


EXAMPLES = (
    ("Motion lights", "examples/motion_lights.py", example_circuit),
    ("LED", "examples/led.py", led),
    ("Digital buzzer", "examples/buzzer.py", buzzer),
    ("Passive buzzer", "examples/buzzer_passive.py", passive_buzzer),
    ("RGB LED", "examples/RGB_led.py", rgb_led),
    ("LCD1602 clock", "examples/i2c/LCD1602.py", lcd_clock),
    ("MPU6050 motion", "examples/i2c/gyro.py", gyro),
    ("Motion on the LCD", "examples/i2c/motion_display.py", motion_display),
    ("4-digit clock", "examples/4segment.py", four_digit),
    ("DHT11", "examples/dht/DHT11.py", dht11),
    ("Ultrasonic distance", "examples/uds.py", ultrasonic),
    ("Infrared remote", "examples/ir_receiver.py", infrared),
    ("4×4 keypad", "examples/keypad.py", keypad),
)
