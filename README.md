# RPi Simulator

Run Python GPIO and I²C exercises on a virtual Raspberry Pi board. Assign GPIO pins to lights, buzzers, displays, buttons, keypads, and sensors. Add LCD1602 displays and MPU6050 sensors by I²C bus and address.

## Disclaimer

ChatGPT (Codex) wrote the original code for this project, including the simulator, client libraries, and tests. Bundled exercises and device drivers include existing code copied or adapted from course materials and upstream projects. Their original attribution and licensing terms still apply.

The original project code is available under the [MIT License](LICENSE).

## Run

From this directory, use Python 3.10 or newer.

**macOS and Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m rpi_sim
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m rpi_sim
```

## Use the simulator

1. Select **Load demo**, then **Run** to start the built-in demo. **Trigger motion** lights one LED for two seconds. **Press button** lights the other until you select **Release button**. Both can be active together.
2. For your own script, choose **Layout → New layout**, then add components and match their GPIO pins to your script. Each pin picker shows the BCM number and its physical header position. Save or reopen layouts from the **Layout** menu.
3. Select **Browse** to open your script. Use **Python…** if the script needs packages from a different Python environment. Select **Run**. The console shows output and tracebacks, and **Send** enters a line into Python's `input()`.

The simulator restores your last layout and selected script when you reopen it. Component changes are remembered even before you export a layout to JSON.

A push button drives its pin low while held and releases it to the configured pull resistor. Configure a grounded button with `GPIO.PUD_UP` to get a high level on release. A PIR sensor drives high during motion and low when clear. LEDs default to lighting on a high output, with an active-low option in component settings.

Scripts keep their `import RPi.GPIO as GPIO` import. The simulator supports `BCM` and `BOARD` numbering, setup, digital input and output, pulls, edge callbacks with debounce, `event_detected()`, PWM, and cleanup. Simulated DHT11, ultrasonic, and infrared sensors also support `GPIO.capture_pulses()`.

### Bundled examples

Choose **Layout → Open layout…** and open the example's JSON file. Then use **Browse…** to select the matching Python script and press **Run**.

| Script | Layout | What to expect |
| --- | --- | --- |
| [LED](examples/led.py) | [led.json](examples/led.json) | The LED on GPIO 18 lights for two seconds. |
| [Digital buzzer](examples/buzzer.py) | [buzzer.json](examples/buzzer.json) | The buzzer on GPIO 17 gives a short beep about once a second. |
| [Passive buzzer](examples/buzzer_passive.py) | [buzzer_passive.json](examples/buzzer_passive.json) | The buzzer on GPIO 18 plays a repeating 440 Hz PWM tone. |
| [RGB LED](examples/RGB_led.py) | [RGB_led.json](examples/RGB_led.json) | The RGB LED cycles through colors using red GPIO 12, green GPIO 13, and blue GPIO 19. |
| [Motion lights](examples/motion_lights.py) | [motion_lights.json](examples/motion_lights.json) | The button and PIR sensor control separate LEDs in the built-in demo. |
| [LCD1602 clock](examples/i2c/LCD1602.py) | [LCD1602.json](examples/i2c/LCD1602.json) | The 16×2 LCD at `0x27` shows the temperature and clock. On desktops without a CPU temperature file, the example uses 42 °C. |
| [MPU6050 motion](examples/i2c/gyro.py) | [gyro.json](examples/i2c/gyro.json) | The driver initializes the sensor at `0x68` and reports acceleration and rotation. Change the six values on the sensor card while it runs. |
| [Motion on the LCD](examples/i2c/motion_display.py) | [motion_display.json](examples/i2c/motion_display.json) | Both devices share bus 1, and the LCD displays the MPU6050's Z-axis readings. |
| [4-digit clock](examples/4segment.py) | [4segment.json](examples/4segment.json) | The multiplexed 7-segment display shows the time. |
| [DHT11](examples/dht/DHT11.py) | [DHT11.json](examples/dht/DHT11.json) | Change temperature and humidity on the card, then watch the next reading on GPIO 17. |
| [Ultrasonic distance](examples/uds.py) | [uds.json](examples/uds.json) | Set the distance or select **No echo** to test a timeout. Trigger uses GPIO 4 and Echo uses GPIO 17. |
| [Infrared remote](examples/ir_receiver.py) | [ir_receiver.json](examples/ir_receiver.json) | Press a key on the remote card and see the decoded key in the script console. The receiver uses GPIO 17. |
| [4×4 keypad](examples/keypad.py) | [keypad.json](examples/keypad.json) | Hold a key on the keypad card and see it in the script console. Rows R1–R4 use GPIO 25, 8, 7, and 1, and columns C1–C4 use GPIO 12, 16, 20, and 21. |

Buzzers play through the system's default audio output. A digital HIGH plays a fixed tone, and short digital pulses are extended to a brief audible beep. PWM plays at the requested frequency when the duty cycle is between 0% and 100%. A 0% duty cycle is silent, and a 100% duty cycle behaves like a steady HIGH.

RGB LEDs combine the digital or PWM brightness of their red, green, and blue channels and display the resulting hex color. Select active-low polarity for a common-anode RGB LED. Standard LEDs also show PWM brightness.

The 4-digit display assigns eight segment lines (A–G and DP) and four digit select lines. Configure the two polarities separately. The clock example uses active-high segment lines and active-low digit select lines.

The 4×4 keypad assigns four row lines (R1–R4) and four column lines (C1–C4). Holding a key joins its row line to its column line, so an input reads the level the other line drives and otherwise falls back to its pull resistor. Both common scans work: drive one row HIGH and read columns set up with `GPIO.PUD_DOWN`, or drive one row LOW and read columns set up with `GPIO.PUD_UP`. Edge callbacks fire on the input lines.

DHT11, ultrasonic echo, and infrared waveforms can be sampled locally with `GPIO.input()`. Polling accuracy depends on how the desktop schedules Python. The bundled sensor examples use `GPIO.capture_pulses(pin, timeout=...)` when it is available to receive one complete frame as `(level, microseconds)` pairs. It returns `None` on timeout. The examples retain their polling paths for Raspberry Pi hardware.

## Wiring Lab

Wiring Lab is a separate breadboard mode in its own window. It doesn't change the component layout above. Select **Wiring Lab** in the simulator's header, or start it directly:

```sh
python -m rpi_sim.wiring
```

The window shows a Raspberry Pi 4 with its 40-pin header next to a breadboard. Drag a part from the **Parts** list onto the breadboard, then drag from a header pin or hole to another one to add a jumper wire. Wires from 3V3 and 5V start red, and wires from GND start black. Drag a wire end to move it, and press <kbd>R</kbd> to rotate a selected part or <kbd>Delete</kbd> to remove it. Right-click a part or wire for its color, resistance, or I²C address. Click and hold a button's cap or a keypad key to press it, and click a PIR dome to trigger motion. Hover over any pin or hole to see its voltage and highlight everything on the same net.

The breadboard follows the usual layout. Holes a–e and f–j join in each numbered column, and the + and − rails run along the top and bottom edges. Legs that land between holes are marked orange and stay unconnected. Modules such as the LCD can stay off the breadboard and be wired leg by leg.

Scripts use the same **Run** button and `RPi.GPIO` and `smbus` imports, but the result depends on the wiring. A DC solver models GPIO drive strength, internal pulls, the fixed I²C pull-ups, LED forward voltages, and resistors. PWM dims LEDs by duty cycle. **Circuit check** reports short circuits, LEDs without a series resistor, GPIOs over 16 mA, floating inputs, and voltages above 3.3 V on a GPIO. The LCD1602 joins I²C bus 1 only when GND, VCC, SDA (pin 3), and SCL (pin 5) are all connected.

Available parts: resistors, single-color LEDs, RGB LEDs (common anode or cathode), push buttons, active and passive buzzers, a 4-digit 7-segment display, a PIR sensor, a DHT11, an HC-SR04 ultrasonic sensor, an IR receiver, a 4×4 membrane keypad, an LCD1602 with an I²C backpack, and an MPU6050 (GY-521). Select a sensor to change its readings in **Selected part**. That panel also has the IR remote's keys and the MPU6050's acceleration and rotation.

Sensors and displays attach only when they're powered and their signal pins reach a GPIO, directly or through series resistors. The HC-SR04 needs 5 V, and its 5 V echo must reach the Pi through a voltage divider. An MPU6050 uses address 0x69 when AD0 is high. A passive buzzer sounds only on a PWM signal. Circuit check also flags 7-segment segment lines wired without a resistor.

**Examples** wires each [bundled exercise](#bundled-examples) the way the class diagrams do and selects its script:

- LEDs connect the GPIO to the anode, with 220 Ω from the cathode to GND.
- The RGB LED is common anode, with its long leg on 3V3 and one 220 Ω resistor per color. A color lights when its GPIO is low, so the bundled script's colors appear inverted.
- The 4-digit display straddles the center gap. Each segment line has a 100 Ω resistor, and the digit lines go straight to the GPIOs.
- The HC-SR04 runs on 5 V. Its echo reaches GPIO 17 through 330 Ω, with 470 Ω to GND.
- The PIR sensor runs on 5 V. The DHT11 and IR receiver are three-pin modules with S, +, and − legs, powered from 3V3.
- The LCD1602 and MPU6050 connect straight to the header with jumper wires.
- The keypad's eight ribbon pins sit in row a, with R1–R4 and C1–C4 wired to the script's GPIOs.

The bundled scripts keep their own GPIO numbers. The project autosaves, and **Project → Save…** exports it as a `.wiring.json` file. When both windows are open, only the first one accepts terminal and IDE scripts on port 8765. Scripts started with **Run** work in both.

## Run a script from your terminal or IDE

On your PC, activate the Python environment you use for the script. From the `rpi-sim` directory, install the library and run the LED exercise.

```sh
python -m pip install .
python examples/led.py
```

Keep the simulator open with `examples/led.json` loaded. The LED exercise turns on the component at BCM GPIO 18 for two seconds. Launch the exercise in your terminal or IDE as usual and leave the simulator's **Run** button idle.

The `rpi-gpio-sim` package provides `RPi.GPIO`, `smbus`, and `smbus2` without a Qt dependency. Install it in a virtual environment for simulation on a PC. Use the hardware libraries in the Python environment on your Raspberry Pi.

The simulator shows its local address in the header and marks an active terminal or IDE connection as **External script**. Scripts use a persistent TCP connection to `127.0.0.1:8765` by default. Set `RPI_SIM_PORT` to the same value in both environments to use another port. One script controls the board at a time. Disconnecting clears the script's GPIO configuration and leaves the component layout in place.

## I²C simulation

Use `smbus.SMBus(1)` for byte, register, word, and block operations. Use `i2c_msg` with `SMBus.i2c_rdwr()` for raw combined transfers. GPIO and SMBus calls share a connection when a script uses both. The LCD supports the common PCF8574 and PCF8574A address ranges, including `0x27` and `0x3F`. The MPU6050 supports `0x68` and `0x69`. Addresses must be unique within a bus.

The virtual bus models 7-bit and 10-bit addressing, START and repeated START, STOP, acknowledgments, general call, optional Device ID, clock stretching, clock synchronization, arbitration, and SDA recovery. It uses simulated nanosecond timing. The GUI and Python scripts run on the desktop's wall clock.

`SMBus.configure()` selects `standard`, `fast`, `fast-plus`, `high-speed`, or `ultra-fast` mode. Use `trace=True` to record bus transitions and `SMBus.trace()` to retrieve rows of `[time_ns, SCL, SDA, event]`. `SMBus.contend()` starts multiple logical controllers on the same bus at the same simulated instant. The Ultra Fast-mode is write-only and requires a target that explicitly supports it. The bundled LCD and MPU6050 examples use Standard-mode.

```python
from smbus import SMBus, i2c_msg

with SMBus(1) as bus:
    bus.configure(trace=True)
    address = i2c_msg.write(0x68, [0x75])
    identity = i2c_msg.read(0x68, 1)
    bus.i2c_rdwr(address, identity)
    print(hex(list(identity)[0]))
    print([event for _, _, _, event in bus.trace() if event])
```

Load `examples/i2c/gyro.json` before running this snippet. The MPU6050 model simulates the register reads, memory verification, and FIFO behavior used by the driver's DMP initialization. Its FIFO supplies a stationary quaternion and the configured motion axes. The bus trace represents digital transitions and simulated time. Run the protocol and device tests with `python -m unittest discover -s tests`.

## Development summary

The project started with a goal of running existing Raspberry Pi GPIO exercises locally on macOS, Windows, and Linux. The Python and PySide6 desktop app uses direct pin assignment and supports multiple virtual LEDs, push buttons, and PIR sensors on one board. It can save component layouts and run existing scripts with an interactive console.

The next step was to support scripts launched from a terminal or IDE. The installable `rpi-gpio-sim` library keeps the original `RPi.GPIO` import and exchanges newline-delimited JSON with the desktop app over one persistent localhost TCP connection. The simulator acknowledges GPIO commands and pushes sensor edge events over the same connection. Both launch paths share one board model. A separate HTTP API was discussed and deferred.

The macOS checks ran unchanged LED, button, PIR, and BOARD-numbered blink exercises. They also verified simultaneous components, callbacks that make GPIO calls over TCP, and pin cleanup after a disconnect. In a loopback benchmark of 1,000 `GPIO.input()` calls, the median round-trip latency was 53 µs and the 95th percentile was 122 µs.

The standalone [LED example](examples/led.py) was copied unchanged from the original exercise. The project was published on GitHub with `master` as the default branch. [Public repository](https://github.com/bandjeo/rpi-sim)

PWM support added duty-cycle and frequency control, buzzer playback through the system's default audio output, and RGB LED color mixing. The original digital buzzer, passive PWM buzzer, and RGB LED exercises were copied into `examples` with matching layouts. The workspace virtual environment was updated with PySide6 Addons for Qt Multimedia.

The I²C work added `smbus` and `smbus2` compatibility on the same connection as GPIO. The digital bus uses simulated nanosecond timing for transfers and SDA/SCL traces. It models 7-bit and 10-bit addressing, repeated starts, clock stretching, arbitration, and bus recovery. The LCD1602 and MPU6050 can share a bus, as shown in the bundled motion display example.

On macOS, the supplied MPU6050 driver completed DMP initialization in about 1.3 seconds and reported motion at roughly 10 Hz. The LCD demo ran at both backpack addresses, and the installed client used I²C and GPIO together over TCP. [I²C examples](examples/i2c) · [Protocol and device tests](tests/test_i2c.py)

The simulator added a multiplexed four-digit display, a DHT11 temperature and humidity sensor, an ultrasonic distance sensor with a no-echo mode, and an infrared receiver with an on-screen remote. Each component has a bundled exercise and layout. The timed sensor examples capture complete GPIO pulse trains, and the infrared example was verified over localhost TCP with the installed client. [Bundled examples](#bundled-examples) · [GPIO device tests](tests/test_gpio_devices.py)

The app now restores the last layout and selected script on startup, including unsaved component edits and intentionally empty layouts. Restart tests verified that the session restores independently of any exported JSON layout.
