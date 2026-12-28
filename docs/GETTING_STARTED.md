# Getting started

[Documentation index](README.md)

PyPinBridge runs on the Python host, not the Arduino. The Arduino runs a
PinBridge-enabled sketch. Connect the Arduino to the host by USB serial.

## Prepare the Arduino

1. Install the [PinBridge library](https://github.com/topquark22/PinBridge)
   and its firmware dependencies as described in that repository.
2. Upload the [Minimal sketch](../examples/pi_gpio/pi_gpio.ino)
   using the correct Arduino board, processor/bootloader and serial port.
3. Close Arduino Serial Monitor (and any other program using that port).

Minimal registers `led` (the built-in LED on classic Nano D13) and
`switch` (Nano D2 with internal pull-up). It configures both itself.
The sketch determines which resources are available, not the Python host.
For the blink test, no additional wiring is needed.

## Install PyPinBridge

Use Python 3.11 or later. Install the package and its dependencies
into a virtual environment. The commands below install from a checkout
in editable mode for development. Use `python -m pip install .` instead
for an ordinary installation from the source tree, or install a built
wheel using `python -m pip install /path/to/wheel.whl`.

After a release is published to PyPI, `python -m pip install PyPinBridge`
installs the package without a checkout. Download the matching GitHub
release for sketches, example programs and documentation. See
[Packaging and releases](PACKAGING.md) for details.

### Raspberry Pi and Linux

On Raspberry Pi OS or Debian, install venv support if necessary:

```sh
sudo apt install python3-venv
```

Then, as your normal user, from the repository root:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

If your system reports an externally managed environment (PEP 668),
use the virtual environment rather than installing packages system-wide.
Do not use sudo pip. Verify the installed Python is at least 3.11.
On macOS, use the same venv commands with a suitable Python installation;
macOS hardware execution has not yet been tested.

### Windows

Use native Windows CPython rather than Cygwin Python. For example, in
PowerShell with Python 3.12 installed:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

Either invoke that interpreter directly for each command or activate the
environment with its PowerShell activation script if permitted by your
execution policy. The remaining examples use `python` to mean the interpreter
in which PyPinBridge was installed. The name of the virtual environment
is your choice; it is not distributed with the repository.

### Dependencies

The initial pinned runtime versions in [pyproject.toml](../pyproject.toml)
are installed automatically by pip:

| Package | Version | Purpose |
|---|---|---|
| smpclient | 7.5.0 | SMP client and USB serial transport |
| smp | 4.3.0 | SMP request/response types and headers |
| cbor2 | 6.3.0 | CBOR encoding/decoding |
| pydantic | 2.13.4 | SMP model support |
| pyserial | 3.5 | Serial port access |

No native RPi.GPIO library is needed, even on Raspberry Pi. You do not
need to install TinyCBOR on the Python host for ordinary use; it is a
firmware dependency. Cygwin's Python ABI is not supported by the initial
Pydantic core build toolchain. See [Troubleshooting](TROUBLESHOOTING.md).

Check installation without opening a serial port:

```sh
python -c "from pypinbridge import PinBridge; print('PyPinBridge installed')"
```

## Select the serial port

| Host | Typical port |
|---|---|
| Windows | `COM3` (see Device Manager or Arduino IDE) |
| Raspberry Pi / Linux | `/dev/ttyUSB0` or `/dev/ttyACM0` |
| macOS | `/dev/cu.usbserial…` or `/dev/cu.usbmodem…` |

These are examples, not defaults. Use your actual port. On Linux:

```sh
ls /dev/ttyUSB* /dev/ttyACM* 2>/dev/null
```

Compare before/after plugging in the board if several devices are present.
On Raspberry Pi OS, if serial access is denied and the device belongs to
the dialout group, add your normal user to it and log out/in:

```sh
sudo usermod -aG dialout "$(id -un)"
```

No root access is needed for ordinary GPIO calls.

## First blink

From the repository root, with the Minimal sketch running:

```sh
python tests/blink.py --port /dev/ttyUSB0
```

Substitute your actual port, e.g. COM3 on Windows. The script blinks
the built-in LED five times with a half-second interval and leaves it
off on normal completion. Observe the LED marked L, not the power or
serial activity LEDs. This is an intentional hardware write.

The equivalent basic application using the public Arduino-style API is:

```python
from time import sleep
from pypinbridge import PinBridge

with PinBridge(port="/dev/ttyUSB0",
               expected_app="Minimal", expected_appver="1.0.0") as bridge:
    print(bridge.application_info)
    print(bridge.gpio.resources())
    for _ in range(5):
        bridge.arduino.digitalWrite("led", bridge.arduino.HIGH)
        sleep(0.5)
        bridge.arduino.digitalWrite("led", bridge.arduino.LOW)
        sleep(0.5)
```

The sketch configured the fixed LED resource, so there is no pinMode
call. Closing the connection does not turn an output off; the final LOW
is explicit. If a write fails, the physical state may be uncertain.

To migrate a Pi application, continue with the [RPi.GPIO guide](RPI_GPIO.md).
For named methods and application-defined commands, see
[Sketch methods and custom services](SKETCH_SERVICES.md).
