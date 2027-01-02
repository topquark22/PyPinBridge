# Getting started

[Documentation index](README.md)

PyPinBridge runs on the Python host, not the Arduino. The Arduino runs a
PinBridge-enabled sketch. Connect the Arduino to the host by USB serial.

## Prepare the Arduino

1. Install PinBridge through Arduino Library Manager and accept the
   TinyCBOR-Embedded dependency. See the
   [Arduino installation guide](https://github.com/topquark22/PinBridge/blob/main/docs/GETTING_STARTED.md)
   for Arduino CLI and manual installation alternatives.
2. Upload **File > Examples > PinBridge > minimal** using the correct
   Arduino board, processor/bootloader and serial port. Alternatively,
   use the [Minimal sketch](../examples/pi_gpio/pi_gpio.ino) in the
   PyPinBridge source archive.
3. Close Arduino Serial Monitor (and any other program using that port).

Minimal registers `led` (the built-in LED on classic Nano D13) and
`switch` (Nano D2 with internal pull-up). It configures both itself.
The sketch determines which resources are available, not the Python host.
For the blink test, no additional wiring is needed.

## Install PyPinBridge

Use Python 3.11 or later. Install the released package and its
dependencies from [PyPI](https://pypi.org/project/PyPinBridge/) into a
virtual environment. No source checkout is required for ordinary use.
PyPinBridge 1.1.0 is the intended client for PinBridge 1.2.1; library
release versions need not match. See the shared
[compatibility matrix](https://github.com/topquark22/PinBridge/blob/main/docs/COMPATIBILITY.md).

The commands below install the latest PyPI release; to select a
particular release, use `python -m pip install PyPinBridge==1.1.0`,
for example. For sketches, example programs and test scripts, download
and extract the source archive of the
[PyPinBridge GitHub release](https://github.com/topquark22/PyPinBridge/releases)
matching your installed Python package. Source installation is described
below.

### Raspberry Pi and Linux

On Raspberry Pi OS or Debian, install venv support if necessary:

```sh
sudo apt install python3-venv
```

Then, as your normal user, in a directory of your choice:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install PyPinBridge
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
.\.venv\Scripts\python.exe -m pip install PyPinBridge
```

Either invoke that interpreter directly for each command or activate the
environment with its PowerShell activation script if permitted by your
execution policy. The remaining examples use `python` to mean the interpreter
in which PyPinBridge was installed. The name of the virtual environment
is your choice; it is not distributed with the repository.

### Source installation and development

For an unreleased version or development, clone the repository:

```sh
git clone https://github.com/topquark22/PyPinBridge.git
cd PyPinBridge
```

Alternatively, extract a source archive and enter its root directory.
Using the virtual environment created above, install from source:

```sh
python -m pip install .
```

For development, install in editable mode instead:

```sh
python -m pip install -e ".[test]"
```

A locally built wheel can also be installed with
`python -m pip install /path/to/wheel.whl`. On Windows, use the
virtual environment's Python interpreter for these commands.
See [Packaging and releases](PACKAGING.md) and [Testing](TESTING.md).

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

With the Minimal sketch running, save the following program as a
Python file and run it with the interpreter in which PyPinBridge is
installed. It uses the public Arduino-style API and does not require
a repository checkout. Substitute your actual port, e.g. COM3 on Windows.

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

The program blinks the built-in LED five times with a half-second
interval and leaves it off on normal completion. Observe the LED
marked L, not the power or serial activity LEDs. This is an intentional
hardware write. Alternatively, run the equivalent hardware test from
the root of the extracted PyPinBridge source archive or a checkout:

```sh
python tests/blink.py --port /dev/ttyUSB0
```

The sketch configured the fixed LED resource, so there is no pinMode
call. Closing the connection does not turn an output off; the final LOW
is explicit. If a write fails, the physical state may be uncertain.

To migrate a Pi application, continue with the [RPi.GPIO guide](RPI_GPIO.md).
For named methods and application-defined commands, see
[Sketch methods and custom services](SKETCH_SERVICES.md).
