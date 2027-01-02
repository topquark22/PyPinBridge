# PyPinBridge

[![PyPI version](https://img.shields.io/pypi/v/pypinbridge)](https://pypi.org/project/PyPinBridge/)

PyPinBridge is a platform-independent Python client for
[PinBridge](https://github.com/topquark22/PinBridge), a lightweight framework
for remote procedure calls (RPC) and discoverable embedded services.

Over USB serial, a Python program can invoke explicitly registered C++
functions and object methods on a microcontroller, pass typed arguments
and receive results in the same transaction. It can discover the sketch's
methods, identify versioned custom services, query application state,
change configuration or request application actions.

Remote GPIO is one application of the framework. PyPinBridge also
provides a native named-resource API, an Arduino-style API, and a
supported subset of RPi.GPIO that maps BCM/BOARD channels to explicitly
configured resource names. The Arduino sketch owns its hardware and
application logic; no physical pin is exposed implicitly, and none of
the interfaces access native Raspberry Pi GPIO.

Targets PinBridge private GPIO/metadata contracts v2.0 and named method
contract v1.0 (SMP v2). The earlier numeric-pin contract is not supported.
PinBridge and PyPinBridge are released independently; PyPinBridge 1.1.0
is the intended client for PinBridge 1.2.1. See the shared
[versioning and compatibility matrix](https://github.com/topquark22/PinBridge/blob/main/docs/COMPATIBILITY.md).

See the [documentation index](docs/README.md) for installation, configuration,
API references, examples, testing and troubleshooting.

## Installation

Python 3.11 or later is required. Install the latest release from
[PyPI](https://pypi.org/project/PyPinBridge/) into a virtual environment:

```sh
python -m pip install PyPinBridge
```

To install a specific release, append its version to the package name
(e.g. `python -m pip install PyPinBridge==1.1.0`).

For a source installation instead, download the source archive or
clone the repository and run from its root:

```sh
python -m pip install .
```

For development, use `python -m pip install -e .` instead. You can also
install a built wheel directly with pip, without cloning the repository.
The distribution is named PyPinBridge; Python imports use `pypinbridge`.

See [Getting started](docs/GETTING_STARTED.md) for virtual environment
setup, Arduino installation and your first connection. The
[packaging guide](docs/PACKAGING.md) describes building distributions
and publishing to PyPI. No repository checkout is required to use
the installed Python API. For the examples and test scripts, download
and extract the source archive of the
[GitHub release](https://github.com/topquark22/PyPinBridge/releases)
matching your installed Python package, or use a development checkout.

On Windows, use native Windows Python, not Cygwin Python. The initial
qualified dependency versions are smpclient 7.5.0, smp 4.3.0, cbor2 6.3.0,
pydantic 2.13.4 and pyserial 3.5. Installation adds these automatically.

## Examples

Each example directory contains its Arduino sketch and Python client,
along with usage instructions and any required configuration.

- [rpc](examples/rpc/README.md) — invoke a C++ function with arguments and receive its result.
- [named_methods](examples/named_methods/README.md) — invoke methods of a C++ application object.
- [pi_gpio](examples/pi_gpio/README.md) — RPi.GPIO-compatible switch and LED control.

## Communicating with the sketch

### Remote procedure calls (RPC)

Upload the paired [rpc sketch](examples/rpc/rpc.ino) and close Arduino
Serial Monitor. The sketch exposes an ordinary C++ function that adds
two integers. Invoke it from Python using the actual serial port:

```python
from pypinbridge import RPC

with RPC(port="COM3", app="RpcDemo", appver="1.0.0") as rpc:
    result = rpc.add(a=17, b=25)
    print(result["result"])  # 42
```

The function runs on the Arduino, not on the host. PyPinBridge sends
the typed arguments and returns the result dictionary from a single
SMP method call. The same mechanism can expose application-specific
operations, without involving GPIO at all. The RPC context manager uses
one connection for all calls in the block. An existing PinBridge client
can use `bridge.rpc.add(a=17, b=25)`; the original explicit
`bridge.call("add", {"a": 17, "b": 25})` API remains supported.

### Application object methods

For the paired [named_methods sketch](examples/named_methods/named_methods.ino):

```python
from pypinbridge import PinBridge

with PinBridge(port="COM3", expected_app="ThresholdDemo",
               expected_appver="1.0.0") as bridge:
    print(bridge.methods())
    bridge.rpc.setThreshold(value=42)
    print(bridge.rpc.getThreshold()["value"])
```

Discovery does not invoke methods or reveal their argument schemas.
Specify the expected application identity and version before calling a
method (or explicitly confirm them with `bridge.expect_application`
after inspecting metadata). Named methods select the registered read or
write operation automatically.

### Custom SMP services

A separately registered custom SMP group is accessed with
`bridge.service("org.example.temperature", major=1)` (a hypothetical
contract), followed by `service.read(command, arguments)` or
`service.write(command, arguments)`. Specify group if the contract is
ambiguous. Use only documented commands and flat scalar arguments.
Both APIs use the same connection as GPIO and return result dictionaries.
See [Sketch services](docs/SKETCH_SERVICES.md) for contracts, argument
and result types, service discovery and error handling.

## Native and Arduino-facing API

Upload [pi_gpio.ino](examples/pi_gpio/pi_gpio.ino) (the Minimal sketch)
and close Arduino Serial Monitor. Select the actual port explicitly:

```python
from pypinbridge import PinBridge

with PinBridge(port="COM3") as bridge:
    print(bridge.device_info, bridge.application_info)
    print(bridge.gpio.resources())
    bridge.arduino.digitalWrite("led", bridge.arduino.digitalRead("switch"))
```

The Minimal sketch owns the hardware. Its switch and LED are fixed
resources, so no pinMode is needed. Use `bridge.gpio` for native named
`setup`, `read`, `write`, `analog_read`, `pwm`, `release` and
`cleanup(names)`, or `bridge.arduino` for Arduino-style `pinMode`,
`digitalRead`, `digitalWrite`, `analogRead`, `analogWrite`,
`release` and `cleanup(names)`. Names are exact registered strings,
not pin numbers. Configurable resources accept `Mode.INPUT`,
`Mode.INPUT_PULLUP` or `Mode.OUTPUT` where supported.

Opening a serial port may reset some boards; boot_delay defaults to
2 seconds. The request, startup and discovery timeouts default to 0.5,
5 and 10 seconds, respectively. The client reports both the advertised
packet size and effective request limit in `bridge.capacity` (128/124
bytes for the classic Nano with smpclient Auto mode).

## RPi.GPIO-compatible API

See the [RPi.GPIO migration guide](docs/RPI_GPIO.md) for a minimal
application example, configuration and compatibility limits.

Edit [examples/pi_gpio/minimal.toml](examples/pi_gpio/minimal.toml) to select your port and
the mapping for your sketch. BCM 17 maps to "switch" and BCM 18 to "led";
these are examples, not default pins.

```python
import pypinbridge.GPIO as GPIO

GPIO.configure(config="examples/pi_gpio/minimal.toml")
GPIO.setmode(GPIO.BCM)
try:
    GPIO.setup(17, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    GPIO.setup(18, GPIO.OUT)
    GPIO.output(18, GPIO.input(17))
    GPIO.cleanup()
finally:
    GPIO.close()
```

Use BOARD 11 and 12 with GPIO.BOARD for the same example.
The facade supports scalar channels, lists/tuples for setup, output and
cleanup, and scalar broadcast or per-channel value sequences. All selected
channels are locally validated before callback dispatch; a remote
failure can leave a partially completed batch. Fixed-function setup does
not send MODE. PUD_DOWN, edge events and RPi.GPIO PWM/frequency APIs are
not supported. The facade never accesses host GPIO.

Configuration can also be selected with the PYPINBRIDGE_CONFIG environment
variable; explicit constructor arguments override file settings.
The mapping must identify the expected sketch application and version,
unique resource names, fixed or configurable semantics and an explicit
local-only or release cleanup policy. No port is guessed by default.
Use `GPIO.configure(client)` to share a configured PinBridge instance.

## Lifetime and errors

`PinBridge(...)` stores configuration, `connect()` opens and discovers
the sketch, and `close()` closes the serial connection. Context-manager
exit closes only: it does not release or turn off outputs. A fresh
session does not reset provider state. RELEASE and compatibility cleanup
are explicit, application-specific operations.

Requests serialize across threads. Errors subclass `PinBridgeError`;
remote errors preserve numeric codes and request context. An ambiguous
reply, timeout, disconnect or stale session blocks further ordinary calls
until explicit `reconnect()`. Prior service handles and GPIO setup
bindings become stale; never assume an output was restored or stopped.
No dispatched mutation is automatically retried. A native mutation or
application callback can invalidate facade setup knowledge; perform
setup again before issuing new facade operations.

## Design

- [Requirements](design/REQUIREMENTS.md)
- [Protocol and firmware review](design/PROTOCOL_REVIEW.md)
- [Proposed architecture and implementation plan](design/ARCHITECTURE.md)

## Tests

- [SMP client interoperability and physical Nano smoke test](tests/smpclient/README.md)
- [Built-in LED blink test using the public client](tests/blink.py)
- [RPi.GPIO compatibility hardware test](tests/rpi_gpio.py)
- [Deterministic client tests](tests/test_client.py)
- [Native controller integration tests](tests/test_native.py)

### Hardware blink test

Run the following scripts from the root of the extracted source archive
or a repository checkout, using the interpreter with PyPinBridge installed.

Upload PinBridge's `examples/minimal` or `examples/basic_gpio` sketch, and
close the Arduino Serial Monitor. With PyPinBridge installed, run:

```sh
python tests/blink.py --port COM3
```

Use the actual serial port (e.g. `/dev/ttyUSB0` on Linux). On Windows,
use native Windows Python rather than Cygwin Python. The test discovers
the registered `led` resource, then blinks it five times with a half-second
interval and leaves it off on successful completion. Use `--count` and
`--interval` to customize. The script attempts to turn the LED off on
interruption while the session remains usable.
This establishes a new PinBridge session and intentionally writes to the
LED; confirm the physical blinks in addition to the reported SMP success.

### RPi.GPIO compatibility hardware test

With PyPinBridge installed and the Nano running PinBridge's
`examples/minimal` sketch, run:

```sh
python tests/rpi_gpio.py --port /dev/ttyUSB0
```

The test uses the module-level `pypinbridge.GPIO` facade, and explicitly
maps the sketch's switch to BCM 17 (BOARD 11) and LED to BCM 18
(BOARD 12). It reads the switch, blinks the LED three times in BCM mode,
cleans up the local bindings, then repeats in BOARD mode. No signal is
sent to the Raspberry Pi's physical GPIO header. No root or native RPi.GPIO
library is required.

For the Debounce sketch from PinBridge 1.2.1 or later, specify
`--sketch basic_gpio`; for the earlier sketch, use `--sketch basic_gpio_legacy`.
For the [LED diagnostic sketch](tests/smpclient/led_diagnostic/led_diagnostic.ino),
specify `--sketch led_diagnostic` (output only). The script validates the
explicit expected sketch identity before using its mapping. The default
`minimal` matches only the Minimal sketch.

With the Minimal or basic_gpio sketch, use `--check-input` for
interactive HIGH/LOW/HIGH verification in each numbering mode. Press and
release the switch attached to Nano D2, or, with no other circuitry
connected to D2 and the named sketch running, briefly jumper Nano D2
to Nano GND as prompted. Do not connect the Pi header. The LED is
deliberately left off on normal completion; local-only cleanup by
itself does not change hardware.

### Automated tests

From a development checkout, with a virtual environment active:

```sh
python -m pip install -e ".[test]"
python -m pytest
bash tests/run-native.sh /path/to/PinBridge /path/to/TinyCBOR-Embedded
bash tests/smpclient/run.sh /path/to/PinBridge /path/to/TinyCBOR-Embedded
```

The first pytest run needs no physical hardware. The native tests require
separate checkouts of PinBridge and
[TinyCBOR-Embedded](https://github.com/topquark22/TinyCBOR-Embedded)
(1.0.0 or later), a Linux/Unix PTY and a C/C++ compiler. The low-level
interoperability suite remains an independent reference.

**Status:** Package version 1.1.0. Release acceptance with PinBridge
1.1.0 included physical Nano GPIO, ADC, PWM, named methods, RPC,
custom services, Raspberry Pi BCM/BOARD blink and switch-input
tests, and USB disconnect/recovery. Native regression and independent
smpclient tests also pass with the PinBridge 1.2.1 development version.
New 1.2.1 physical acceptance has not been performed; macOS library
execution remains untested. See the shared
[validation record](https://github.com/topquark22/PinBridge/blob/main/docs/VALIDATION.md)
for version-specific results and outstanding tests.

The implementation delegates transport and SMP transaction handling to
smpclient. It verifies complete returned envelopes and bounded CBOR
payloads, and treats a corrupt or nonmatching response as a fault rather
than implementing a second serial recovery scanner. Internal buffering,
fragment recovery and per-write timing before a complete packet is
returned are those of the pinned serial dependency. This is not a
hard-real-time or hostile-serial-peer security guarantee.
