"""Pre-wired breadboard circuits for each bundled exercise."""

from .circuit import Circuit, example_circuit, hole_terminal as hole

RED, BLACK = "#e0483e", "#2b2b2b"
YELLOW, GREEN, BLUE, ORANGE, PURPLE, WHITE = "#f2c94c", "#6fcf97", "#56ccf2", "#f2994a", "#bb6bd9", "#eeeeee"


def _ground_rail(circuit):
    circuit.add_wire("pin:6", hole(2, 1), BLACK)


def led():
    circuit = Circuit()
    _ground_rail(circuit)
    circuit.add_wire("pin:12", hole(4, 3), YELLOW)
    circuit.add_part("resistor", 4, 5, props={"ohms": 220})
    circuit.add_part("led", 8, 6, props={"color": "red"})
    circuit.add_wire(hole(9, 3), hole(9, 1), BLACK)
    return circuit


def _buzzer(kind, physical):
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
    circuit = Circuit()
    _ground_rail(circuit)
    circuit.add_part("rgb_led", 10, 6)
    circuit.add_wire(hole(11, 3), hole(11, 1), BLACK)
    for column, physical, color in ((10, 32, RED), (12, 33, GREEN), (13, 35, BLUE)):
        circuit.add_part("resistor", column, 7, rotation=1, props={"ohms": 220})
        circuit.add_wire(f"pin:{physical}", hole(column, 13), color)
    return circuit


def _lcd(circuit, x=4, y=-12):
    lcd = circuit.add_part("lcd", x, y)
    for physical, index, color in ((9, 0, BLACK), (4, 1, RED), (3, 2, BLUE), (5, 3, GREEN)):
        circuit.add_wire(f"pin:{physical}", f"leg:{lcd.id}:{index}", color)
    return lcd


def _mpu(circuit, x=20):
    circuit.add_part("mpu6050", x, 14)
    for offset, physical, color in ((0, 1, RED), (1, 9, BLACK), (2, 5, GREEN), (3, 3, BLUE)):
        circuit.add_wire(f"pin:{physical}", hole(x + offset, 11), color)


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


def four_digit():
    circuit = Circuit()
    circuit.add_part("seven_segment", 20, 4)
    # Top legs: D1 A F D2 D3 B · bottom legs: E D DP C G D4 (physical header pins).
    for column, physical in zip(range(20, 26), (15, 23, 19, 13, 11, 7)):
        circuit.add_wire(f"pin:{physical}", hole(column, 3), (BLUE if physical in (15, 13, 11) else YELLOW))
    for column, physical in zip(range(20, 26), (26, 24, 22, 16, 12, 18)):
        circuit.add_wire(f"pin:{physical}", hole(column, 14), (BLUE if physical == 18 else YELLOW))
    return circuit


def dht11():
    circuit = Circuit()
    circuit.add_part("dht11", 10, 6)
    circuit.add_wire("pin:1", hole(10, 3), RED)
    circuit.add_wire("pin:11", hole(11, 3), YELLOW)
    circuit.add_wire("pin:6", hole(12, 3), BLACK)
    return circuit


def ultrasonic():
    circuit = Circuit()
    circuit.add_part("ultrasonic", 10, 6)
    circuit.add_wire("pin:2", hole(10, 3), RED)
    circuit.add_wire("pin:7", hole(11, 3), YELLOW)
    circuit.add_wire("pin:6", hole(13, 3), BLACK)
    # ECHO is a 5 V signal: divide it with 1 kΩ over 2 kΩ before GPIO17.
    circuit.add_part("resistor", 12, 7, rotation=1, props={"ohms": 1_000})
    circuit.add_part("resistor", 12, 12, props={"ohms": 2_000})
    circuit.add_wire("pin:11", hole(12, 13), GREEN)
    circuit.add_wire(hole(16, 14), hole(16, 17), BLACK)
    circuit.add_wire("pin:14", hole(19, 17), BLACK)
    return circuit


def infrared():
    circuit = Circuit()
    circuit.add_part("ir", 10, 6)
    circuit.add_wire("pin:11", hole(10, 3), YELLOW)
    circuit.add_wire("pin:6", hole(11, 3), BLACK)
    circuit.add_wire("pin:1", hole(12, 3), RED)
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
)
