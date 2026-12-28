# RPi.GPIO compatibility example

The [Arduino sketch](pi_gpio.ino) is the Minimal application. It exposes
the Nano's D2 input (switch) and built-in LED (led) over USB serial.
The [Python client](pi_gpio.py) uses PyPinBridge's RPi.GPIO-compatible
API to read the switch and set the LED to the same logic level.

1. Install PinBridge and TinyCBOR-Embedded in Arduino IDE. The sketch uses
   `ResourceBuilder`, which requires PinBridge from `main` (or a later
   release containing the builder); PinBridge 1.0.0 does not include it.
   Open pi_gpio.ino, select the classic Nano and its processor and
   serial port, then compile and upload.
2. Close Arduino Serial Monitor. Edit [minimal.toml](minimal.toml)
   to set the actual serial port (e.g. COM3 or /dev/ttyUSB0).
3. With PyPinBridge installed in your Python environment, run from the
   repository root:

   ```sh
   python examples/pi_gpio/pi_gpio.py examples/pi_gpio/minimal.toml
   python examples/pi_gpio/pi_gpio.py examples/pi_gpio/minimal.toml --board
   ```

The first command uses BCM numbering and the second uses BOARD numbering.
The configuration maps BCM 17 (BOARD 11) to switch and BCM 18
(BOARD 12) to led. These are logical Python channel numbers, not
physical Arduino or Raspberry Pi connections.

On the Nano, connect a normally open switch between D2 and GND,
or leave D2 unconnected. The internal pull-up makes the input HIGH
when the switch is open and LOW when closed. The script samples the
input once and writes its value to the built-in LED. The local cleanup
does not change the LED state.

Application identity: Minimal, version 1.0.0.

See [RPi.GPIO compatibility](../../docs/RPI_GPIO.md) for details.
