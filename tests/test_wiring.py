import time
import unittest

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGraphicsView

from rpi_sim.widgets import keypad_key_rect, keypad_panel
from rpi_sim.wiring.board import WiredBoard
from rpi_sim.wiring.circuit import Circuit, Drive, example_circuit, hole_terminal
from rpi_sim.wiring.examples import EXAMPLES, four_digit, keypad, passive_buzzer, rgb_led, ultrasonic
from rpi_sim.wiring.scene import G, KEYPAD_RIBBON, WiringScene
from rpi_sim_client import gpio


def led_circuit(resistor=True):
    """GPIO18 (pin 12) → [220 Ω] → red LED → GND."""
    circuit = Circuit()
    circuit.add_wire("pin:12", hole_terminal(0, 3))
    circuit.add_wire("pin:6", hole_terminal(1, 1))
    if resistor:
        circuit.add_part("resistor", 0, 5, part_id="r")
    circuit.add_part("led", 4 if resistor else 0, 6, part_id="led")
    circuit.add_wire(hole_terminal(5 if resistor else 1, 3), hole_terminal(5 if resistor else 1, 1))
    return circuit


class CircuitTests(unittest.TestCase):
    def test_example_is_fully_plugged_in(self):
        circuit = example_circuit()
        for wire in circuit.wires.values():
            self.assertTrue(circuit.valid_terminal(wire.a) and circuit.valid_terminal(wire.b), wire)
        for part in circuit.parts.values():
            for index in range(len(part.spec.legs)):
                self.assertIsNotNone(circuit.leg_hole(part, index), (part.id, index))

    def test_led_with_resistor_follows_gpio(self):
        circuit = led_circuit()
        lit = circuit.solve({12: Drive("out", 1)})
        self.assertAlmostEqual(lit.diode_amps[("led", 0)], (3.3 - 1.8) / (220 + 15 + 33), places=4)
        self.assertEqual(lit.warnings, [])
        self.assertEqual(circuit.solve({12: Drive("out", 0)}).diode_amps[("led", 0)], 0.0)

    def test_led_without_resistor_is_flagged(self):
        solution = led_circuit(resistor=False).solve({12: Drive("out", 1)})
        texts = " ".join(warning.text for warning in solution.warnings)
        self.assertIn("overloaded", texts)
        self.assertIn("GPIO18 (pin 12) is supplying", texts)

    def test_reverse_led_stays_dark(self):
        circuit = led_circuit()
        circuit.parts["led"].rotation = 2
        circuit.parts["led"].x = 5
        self.assertEqual(circuit.solve({12: Drive("out", 1)}).diode_amps[("led", 0)], 0.0)

    def test_input_pull_floating_and_overvoltage(self):
        circuit = Circuit()
        self.assertTrue(circuit.solve({}).pin_floating(11))
        floating = circuit.solve({11: Drive("in")})
        self.assertIn("floating", floating.warnings[0].text)
        self.assertEqual(circuit.solve({11: Drive("in", pull="up")}).pin_level(11), 1)
        # The I²C pins have fixed pull-ups on the Pi.
        self.assertEqual(circuit.solve({3: Drive("in")}).pin_level(3), 1)
        circuit.add_wire("pin:11", "pin:2")
        self.assertIn("can damage the Pi", circuit.solve({11: Drive("in")}).warnings[0].text)

    def test_short_circuit(self):
        circuit = Circuit()
        circuit.add_wire("pin:1", hole_terminal(1, 0))
        circuit.add_wire("pin:9", hole_terminal(2, 0))
        self.assertIn("Short circuit", circuit.solve({}).warnings[0].text)

    def test_project_round_trip(self):
        circuit = example_circuit()
        copy = Circuit()
        copy.load_json(circuit.to_json())
        self.assertEqual(copy.to_json(), circuit.to_json())
        with self.assertRaises(ValueError):
            copy.load_json('{"version": 1, "components": []}')


class WiredBoardTests(unittest.TestCase):
    def setUp(self):
        self.edges = []
        self.circuit = example_circuit()
        self.board = WiredBoard(self.circuit, lambda: None, lambda *edge: self.edges.append(edge))
        self.board.setmode(gpio.BCM)

    def test_button_and_pir_edges(self):
        board = self.board
        board.setup(24, gpio.IN, pull=gpio.PUD_UP)
        board.setup(17, gpio.IN, pull=gpio.PUD_DOWN)
        board.add_event_detect(24, gpio.FALLING, None, 7)
        self.assertEqual(board.input(24), gpio.HIGH)
        button = next(part for part in self.circuit.parts.values() if part.kind == "button")
        button.pressed = True
        board.refresh()
        self.assertEqual(board.input(24), gpio.LOW)
        self.assertEqual(self.edges, [(24, 7)])
        self.assertEqual(board.input(17), gpio.LOW)
        pir = next(part for part in self.circuit.parts.values() if part.kind == "pir")
        pir.active = True
        board.refresh()
        self.assertEqual(board.input(17), gpio.HIGH)

    def test_keypad_key_joins_row_and_column(self):
        board = WiredBoard(keypad(), lambda: None, lambda *edge: self.edges.append(edge))
        board.setmode(gpio.BCM)
        board.setup([25, 8, 7, 1], gpio.OUT, initial=gpio.LOW)
        board.setup([12, 16, 20, 21], gpio.IN, pull=gpio.PUD_DOWN)
        board.add_event_detect(20, gpio.RISING, None, 5)
        next(iter(board.circuit.parts.values())).keys.add((2, 2))  # "9": R3 to C3
        board.refresh()
        self.assertEqual(board.input(20), gpio.LOW)
        board.output(7, gpio.HIGH)
        self.assertEqual([board.input(pin) for pin in (12, 16, 20, 21)], [0, 0, 1, 0])
        self.assertEqual(self.edges, [(20, 5)])
        self.assertEqual(board.state.warnings, [])

    def test_pwm_dims_led(self):
        board = self.board
        board.setup(18, gpio.OUT)
        registration = board.pwm_create(18, 100)
        board.pwm_start(18, registration, 100)
        full = board.state.diode_amps[("led5", 0)]
        board.pwm_duty(18, registration, 25)
        self.assertAlmostEqual(board.state.diode_amps[("led5", 0)], full * 0.25, places=6)

    def test_lcd_joins_the_bus_only_when_wired(self):
        circuit = Circuit()
        lcd = circuit.add_part("lcd", 0, 3, rotation=3, part_id="lcd")
        board = WiredBoard(circuit, lambda: None, lambda *_: None)
        board.refresh()
        self.assertNotIn("lcd", board.components)
        for physical, index in ((6, 0), (2, 1), (3, 2), (5, 3)):
            circuit.add_wire(f"pin:{physical}", circuit.leg_terminal(lcd, index))
        board.refresh()
        self.assertIn((False, 0x27), board.i2c_buses[1].targets)
        circuit.wires.pop(next(iter(circuit.wires)))
        board.refresh()
        self.assertNotIn((False, 0x27), board.i2c_buses[1].targets)


class KeypadPartTests(unittest.TestCase):
    def test_clicked_key_stays_pressed_while_held(self):
        QApplication.instance() or QApplication([])
        scene = WiringScene(keypad())
        scene.rebuild()
        item = next(iter(scene.part_items.values()))
        interacted = []
        scene.part_interacted.connect(interacted.append)
        view = QGraphicsView(scene)
        view.resize(400, 400)
        view.show()
        start = item.pos()
        point = item.mapToScene(keypad_key_rect(keypad_panel(G, KEYPAD_RIBBON), 2, 2).center())  # "9"
        view.centerOn(point)
        position = view.mapFromScene(point)
        QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, pos=position)
        self.assertEqual(item.part.keys, {(2, 2)})
        QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, pos=position)
        self.assertEqual(item.part.keys, set())
        self.assertEqual(interacted, [item.part.id] * 2)
        self.assertEqual(item.pos(), start)


class ExampleTests(unittest.TestCase):
    EXPECTED = {
        "LCD1602 clock": {"lcd"}, "MPU6050 motion": {"mpu6050"}, "Motion on the LCD": {"lcd", "mpu6050"},
        "4-digit clock": {"seven_segment"}, "DHT11": {"dht11"}, "Ultrasonic distance": {"ultrasonic"},
        "Infrared remote": {"ir"},
    }

    def test_examples_are_wired_without_problems(self):
        for title, script, build in EXAMPLES:
            with self.subTest(title):
                circuit = build()
                for wire in circuit.wires.values():
                    self.assertTrue(circuit.valid_terminal(wire.a) and circuit.valid_terminal(wire.b), wire)
                for part in circuit.parts.values():
                    if part.kind not in ("lcd", "mpu6050"):  # wired straight to the header
                        self.assertTrue(all(circuit.leg_hole(part, i) for i in range(len(part.spec.legs))), part)
                board = WiredBoard(circuit, lambda: None, lambda *_: None)
                board.refresh()
                self.assertEqual(board.state.warnings, [])
                self.assertEqual({item.kind for item in board.components.values()}, self.EXPECTED.get(title, set()))

    def test_seven_segment_follows_the_wired_pins(self):
        board = WiredBoard(EXAMPLES[8][2](), lambda: None, lambda *_: None)
        board.refresh()
        display = next(iter(board.components.values()))
        self.assertEqual(display.segment_pins, (11, 4, 23, 8, 7, 10, 18, 25))
        self.assertEqual(display.digit_pins, (22, 27, 17, 24))
        self.assertTrue(display.digit_active_low)

    def test_seven_segment_needs_segment_resistors(self):
        circuit = four_digit()
        self.assertEqual(sum(part.kind == "resistor" for part in circuit.parts.values()), 8)
        resistor = next(part for part in circuit.parts.values() if part.kind == "resistor")
        circuit.add_wire(circuit.leg_terminal(resistor, 0), circuit.leg_terminal(resistor, 1))
        solution = circuit.solve({})
        self.assertIn("100 Ω resistor", " ".join(warning.text for warning in solution.warnings))

    def test_common_anode_rgb_lights_on_low(self):
        circuit = rgb_led()
        part = next(part for part in circuit.parts.values() if part.kind == "rgb_led")
        lit = circuit.solve({32: Drive("out", 0), 33: Drive("out", 1), 35: Drive("out", 1)})
        self.assertGreater(lit.diode_amps[(part.id, 0)], 0.003)
        self.assertEqual(lit.diode_amps[(part.id, 1)], 0.0)
        self.assertEqual(lit.warnings, [])

    def test_passive_buzzer_needs_pwm(self):
        board = WiredBoard(passive_buzzer(), lambda: None, lambda *_: None)
        board.setmode(gpio.BCM)
        board.setup(18, gpio.OUT, initial=gpio.HIGH)
        self.assertEqual(board.state.tones, {})
        board.output(18, gpio.LOW)
        registration = board.pwm_create(18, 440)
        board.pwm_start(18, registration, 50)
        tone = next(iter(board.state.tones.values()))
        self.assertEqual((tone.frequency, tone.duty), (440, 0.5))

    def test_mpu_address_follows_ad0(self):
        circuit = EXAMPLES[6][2]()
        mpu = next(iter(circuit.parts.values()))
        circuit.add_wire(circuit.leg_terminal(mpu, 6), "pin:17")
        board = WiredBoard(circuit, lambda: None, lambda *_: None)
        board.refresh()
        self.assertIn((False, 0x69), board.i2c_buses[1].targets)

    def test_ultrasonic_echo_through_divider(self):
        pulses = []
        circuit = ultrasonic()
        board = WiredBoard(circuit, lambda: None, lambda *_: None, pulse_sent=lambda *frame: pulses.append(frame))
        board.refresh()
        sensor = next(part for part in circuit.parts.values() if part.kind == "ultrasonic")
        sensor.props["distance"] = 100.0
        board.apply_settings(sensor)
        board.setmode(gpio.BCM)
        self.assertEqual(board.setup(17, gpio.IN), {"17": [17, 0]})
        board.setup(4, gpio.OUT, initial=gpio.HIGH)
        time.sleep(0.001)
        board.output(4, gpio.LOW)
        self.assertEqual(pulses, [(17, [(1, round(100 * 2_000_000 / 34300))], 200)])

    def test_ultrasonic_without_divider_is_flagged(self):
        circuit = ultrasonic()
        for part_id in [key for key, part in circuit.parts.items() if part.kind == "resistor"]:
            circuit.remove_part(part_id)
        circuit.add_wire("pin:11", hole_terminal(6, 4))
        board = WiredBoard(circuit, lambda: None, lambda *_: None)
        board.refresh()
        self.assertIn("voltage divider", board.state.warnings[0].text)


if __name__ == "__main__":
    unittest.main()
