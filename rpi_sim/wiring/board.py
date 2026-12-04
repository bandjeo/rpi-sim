"""A GPIO board whose inputs and outputs act through a wired breadboard circuit."""

import time
from dataclasses import dataclass, field

from rpi_sim_client import gpio
from rpi_sim_client.gpio import BCM_TO_BOARD, BOARD_TO_BCM

from ..board import Board, BuzzerTone, Component
from .circuit import DIGIT_ORDER, SEGMENT_ORDER, Drive, Warning_, leg_index


@dataclass
class WiredState:
    solution: object
    diode_amps: dict
    tones: dict
    warnings: list = field(default_factory=list)


class WiredBoard(Board):
    """Run ``RPi.GPIO`` and ``smbus`` requests against ``circuit`` instead of directly assigned components.

    Simple parts (LEDs, buttons, buzzers, the PIR sensor) act only through the DC circuit. Timed
    sensors, displays and I²C modules reuse the simulator's device models: whenever the wiring
    changes, each powered module is attached to the GPIO pins or I²C bus its signal legs reach.
    """

    def __init__(self, circuit, changed, edge_detected, i2c_changed=None, pulse_sent=None):
        self.circuit = circuit
        self.changed = changed
        self._state = None
        self._levels = {}
        self._device_warnings = []
        # perf_counter_ns has microsecond resolution on Windows, where monotonic_ns ticks every ~16 ms
        # and would hide the 10 µs ultrasonic trigger and shorten the DHT11 start signal.
        super().__init__(self._pin_hook, edge_detected, i2c_changed, pulse_sent, clock_ns=time.perf_counter_ns)

    @property
    def state(self):
        if self._state is None:
            self._state = self._compute()
        return self._state

    def drives(self):
        drives = {}
        for physical, bcm in BOARD_TO_BCM.items():
            pin = self.pins[bcm]
            if pin.direction == gpio.OUT:
                level = pin.output
                if pin.pwm and pin.pwm.duty is not None:
                    level = int(pin.pwm.duty > 0)
                drives[physical] = Drive("out", level)
            elif pin.direction == gpio.IN:
                drives[physical] = Drive("in", pull={gpio.PUD_UP: "up", gpio.PUD_DOWN: "down"}.get(pin.pull))
        return drives

    def _compute(self):
        drives = self.drives()
        solution = self.circuit.solve(drives)
        diode_amps = dict(solution.diode_amps)
        buzzer_pwm = {}
        # Average each PWM pin's effect over its duty cycle, one pin at a time.
        for physical, bcm in BOARD_TO_BCM.items():
            pin = self.pins[bcm]
            pwm = pin.pwm
            if pin.direction != gpio.OUT or not pwm or pwm.duty is None or not 0 < pwm.duty < 1:
                continue
            low = self.circuit.solve({**drives, physical: Drive("out", 0)})
            for key, amps in solution.diode_amps.items():
                delta = amps - low.diode_amps.get(key, 0.0)
                diode_amps[key] -= (1 - pwm.duty) * delta
                if key[1] == "buzzer" and abs(delta) > 1e-3:
                    buzzer_pwm[key[0]] = pwm
        tones = {}
        for part_id, amps in solution.buzzer_amps.items():
            if amps <= 0.003:
                continue
            pwm = buzzer_pwm.get(part_id)
            if pwm:
                tones[part_id] = BuzzerTone(pwm.frequency, pwm.duty)
            elif self.circuit.parts[part_id].kind == "buzzer":
                tones[part_id] = BuzzerTone(880.0)
        return WiredState(solution, diode_amps, tones, [*solution.warnings, *self._device_warnings])

    def level(self, bcm):
        if self.pins[bcm].direction == gpio.OUT:
            return super().level(bcm)
        component = self.component_at(bcm)
        if component is not None and self._pulse_source(component, bcm) is not None:
            return super().level(bcm)
        return self.state.solution.pin_level(BCM_TO_BOARD[bcm])

    def physical_state(self, physical):
        """Return "out-high", "out-low", "in" or None for a GPIO header pin."""
        bcm = BOARD_TO_BCM.get(physical)
        if bcm is None:
            return None
        pin = self.pins[bcm]
        if pin.direction == gpio.OUT:
            if pin.pwm and pin.pwm.duty is not None:
                return "out-high" if pin.pwm.duty > 0 else "out-low"
            return "out-high" if pin.output else "out-low"
        return "in" if pin.direction == gpio.IN else None

    def refresh(self):
        """Re-solve after the wiring, a part or its settings changed."""
        self._state = None
        self._sync_devices()
        self._check_edges()
        self.changed()

    def _pin_hook(self, _bcm):
        # GPIO writes can be very frequent (multiplexed displays), so skip the topology pass.
        self._state = None
        self._check_edges()
        self.changed()

    # Devices

    def apply_settings(self, part):
        """Copy a sensor part's settings into its attached device model."""
        component = self.components.get(part.id)
        if component is None:
            return
        props = part.props
        if part.kind == "mpu6050":
            self.set_motion(part.id, tuple(props["acceleration"]), tuple(props["rotation"]))
        elif part.kind == "dht11":
            self.gpio_devices[part.id].configure(float(props["temperature"]), int(props["humidity"]))
        elif part.kind == "ultrasonic":
            self.gpio_devices[part.id].configure(float(props["distance"]), bool(props["no_echo"]))

    def _wanted_components(self, solution, warnings):
        wanted = {}
        for part in self.circuit.parts.values():
            kind = part.kind
            if kind not in ("lcd", "mpu6050", "seven_segment") and not solution.powered.get(part.id):
                continue
            leg = lambda name: self.circuit.leg_terminal(part, leg_index(kind, name))
            bcm = lambda name: BOARD_TO_BCM.get(solution.gpio_for(leg(name)))
            if kind == "lcd" and solution.bus_connected.get(part.id):
                wanted[part.id] = Component(part.id, "lcd", name="LCD1602", bus=1, address=int(part.props["address"]))
            elif kind == "mpu6050" and solution.bus_connected.get(part.id):
                address = 0x69 if (solution.voltage(leg("AD0")) or 0) > 1.65 else 0x68
                wanted[part.id] = Component(part.id, "mpu6050", name="MPU6050", bus=1, address=address)
            elif kind in ("dht11", "ir") and (pin := bcm("DATA" if kind == "dht11" else "OUT")) is not None:
                wanted[part.id] = Component(part.id, kind, pin, part.spec.name)
            elif kind == "ultrasonic":
                trigger, echo = bcm("TRIG"), bcm("ECHO")
                if trigger is not None and echo is not None and trigger != echo:
                    wanted[part.id] = Component(part.id, kind, trigger, part.spec.name, echo_pin=echo)
                    self._check_echo_voltage(part, echo, warnings)
            elif kind == "seven_segment":
                segments = tuple(bcm(name) for name in SEGMENT_ORDER)
                digits = tuple(bcm(name) for name in DIGIT_ORDER)
                if None not in segments + digits:
                    anode = part.props["common"] == "anode"
                    wanted[part.id] = Component(
                        part.id, kind, name=part.spec.name, active_low=anode, segment_pins=segments,
                        digit_pins=digits, digit_active_low=not anode,
                    )
        return wanted

    def _check_echo_voltage(self, part, echo, warnings):
        # The echo output swings to the sensor's supply, so check what the GPIO sees at that level.
        echo_leg = self.circuit.leg_terminal(part, leg_index("ultrasonic", "ECHO"))
        supply = self.state.solution.supply.get(part.id, 0.0)
        high = self.circuit.solve(self.drives(), [(echo_leg, supply, 0.001, "echo-test")])
        volts = high.voltage(f"pin:{BCM_TO_BOARD[echo]}") or 0.0
        if volts > 3.6:
            warnings.append(Warning_("error", f"HC-SR04 ECHO puts {volts:.1f} V on GPIO{echo}. Use a voltage "
                                              "divider (for example 1 kΩ and 2 kΩ) to bring it under 3.3 V."))
        elif volts < 1.65:
            warnings.append(Warning_("warning", f"HC-SR04 ECHO only reaches {volts:.1f} V on GPIO{echo}, "
                                                "which reads as LOW. Check the voltage divider."))

    def _sync_devices(self):
        warnings = []
        solution = self.state.solution
        wanted = self._wanted_components(solution, warnings)
        for component_id in [key for key in self.components if key not in wanted]:
            self.remove_component(component_id)
        for component_id, component in wanted.items():
            if self.components.get(component_id) == component:
                continue
            fresh = component_id not in self.components
            try:
                self.put_component(component)
            except ValueError as error:
                if not fresh:
                    self.remove_component(component_id)
                warnings.append(Warning_("error", f"{self.circuit.describe(self.circuit.parts[component_id])}: {error}"))
                continue
            self.apply_settings(self.circuit.parts[component_id])
        if warnings != self._device_warnings:
            self._device_warnings = warnings
        self._state = None

    def add_event_detect(self, channel, edge, bouncetime, registration):
        super().add_event_detect(channel, edge, bouncetime, registration)
        bcm = self._pin(channel)
        self._levels[bcm] = self.level(bcm)

    def _check_edges(self):
        if not self.edges:
            self._levels.clear()
            return
        for bcm, pin in self.pins.items():
            if pin.direction != gpio.IN:
                self._levels.pop(bcm, None)
                continue
            current = self.level(bcm)
            previous = self._levels.get(bcm)
            self._levels[bcm] = current
            event = self.edges.get(bcm)
            if previous is None or previous == current or not event:
                continue
            edge = gpio.RISING if current else gpio.FALLING
            if event.direction not in (edge, gpio.BOTH):
                continue
            now = time.monotonic()
            if now - event.last_seen >= event.debounce:
                event.last_seen = now
                event.pending = True
                self.edge_detected(event.channel, event.registration)
