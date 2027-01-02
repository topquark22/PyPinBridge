# Migrating an RPi.GPIO application to PyPinBridge

PyPinBridge lets an ordinary Python program use a remote Arduino's
registered GPIO resources through the familiar RPi.GPIO interface.
It works over USB serial on Raspberry Pi and other supported Python
platforms; it never accesses the host's physical GPIO header.

## Minimal application changes

For an application using the supported subset of RPi.GPIO, change the
import:

```python
# Before:
import RPi.GPIO as GPIO

# After:
import pypinbridge.GPIO as GPIO
```

Provide a configuration file identifying the serial port, the expected
Arduino sketch and the mapping from Pi channels to registered PinBridge
resource names. The regular GPIO calls remain the same. For the example
files below, download and extract the source archive of the
[PyPinBridge release](https://github.com/topquark22/PyPinBridge/releases)
matching your installed Python package, or use a development checkout.

The following complete example uses PinBridge's
[Minimal sketch](../examples/pi_gpio/pi_gpio.ino)
on a Nano:

```python
import pypinbridge.GPIO as GPIO

GPIO.configure(config="examples/pi_gpio/minimal.toml", port="/dev/ttyUSB0")
GPIO.setmode(GPIO.BCM)

try:
    GPIO.setup(17, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    GPIO.setup(18, GPIO.OUT)

    # Sample the switch once and copy its logic level to the LED.
    GPIO.output(18, GPIO.input(17))
    GPIO.cleanup()
finally:
    GPIO.close()
```

The example is not a continuous loop. It reads the input once and writes
that value to the LED. To mirror the switch continuously, repeat the
input/output operation in the application's main loop.

`GPIO.configure()` and `GPIO.close()` are the two additional lifecycle
functions. Configuration selects the remote controller; close releases
the serial connection. Configuration and `GPIO.setmode()` do not open
the serial port. The first setup operation connects and validates the
configured sketch and mapping.

## Change only the import

If the existing application must not contain configuration-specific
code, set the `PYPINBRIDGE_CONFIG` environment variable before starting
the program. For example, on Linux or Raspberry Pi:

```sh
export PYPINBRIDGE_CONFIG="$PWD/examples/pi_gpio/minimal.toml"
python my_application.py
```

Or in Windows PowerShell:

```powershell
$env:PYPINBRIDGE_CONFIG = "$PWD\examples\pi_gpio\minimal.toml"
python my_application.py
```

Edit the configuration file to contain the actual serial port
(e.g. `/dev/ttyUSB0` on Linux or `COM3` on Windows). With the environment
variable set, `GPIO.configure()` is not necessary, and an existing
program using the supported GPIO calls can retain its original structure
apart from the import. For explicit serial connection management in a
long-running program, call `GPIO.close()` when finished.

## The channel mapping

The shipped [examples/pi_gpio/minimal.toml](../examples/pi_gpio/minimal.toml) defines a
mapping for the Minimal sketch only:

| BCM | BOARD | Registered resource | Arduino wiring in Minimal |
|---:|---:|---|---|
| 17 | 11 | `switch` | D2, input pull-up |
| 18 | 12 | `led` | D13, built-in LED |

The BCM and BOARD numbers are logical identifiers for the Python
application, **not** Arduino pin numbers. The sketch itself assigns D2
and D13. Only the named resources are used by the protocol; there is no
implicit Nano pin mapping.

The TOML configuration on a Raspberry Pi or Linux host with the Nano at
`/dev/ttyUSB0` is:

```toml
[connection]
port = "/dev/ttyUSB0"
baudrate = 115200

[device]
app = "Minimal"
appver = "1.0.0"

[gpio.bcm_to_resource."17"]
name = "switch"
kind = "fixed-input"
pull = "up"
cleanup = "local-only"

[gpio.bcm_to_resource."18"]
name = "led"
kind = "fixed-output"
cleanup = "local-only"
```

Use `GPIO.setmode(GPIO.BOARD)` and channels 11 and 12 to address the same
resources. Each mapping assigns a unique name to a BCM number. The
configuration must match the actual registered resources and expected
application/version. Other sketches require their own explicit mapping.

The Minimal sketch configures its own pins; `GPIO.setup` establishes the
local binding and checks fixed direction and pull-up semantics without
sending an unsupported MODE command. For a configurable resource,
`GPIO.setup` invokes its declared MODE callback. A fixed output can be
initialized by supplying `initial=GPIO.LOW` or `initial=GPIO.HIGH`;
otherwise its existing state is left unchanged.

## Cleanup and limitations

`GPIO.cleanup()` clears all local setup bindings and the numbering mode.
A per-channel cleanup clears the selected binding. With
`cleanup = "local-only"` it does not alter the Arduino pin or turn off
the LED. With `cleanup = "release"` it invokes the resource's registered
RELEASE callback, if supported. The effect of that callback is defined
by the sketch. `GPIO.close()` closes the connection and clears bindings
without automatically invoking a cleanup callback.

The initial compatibility subset includes:

- `setmode`, `getmode`, `setup`, `input`, `output`, `cleanup`.
- `BCM`, `BOARD`, `IN`, `OUT`, `HIGH`, `LOW`, `PUD_OFF` and `PUD_UP`.
- Scalar channels and lists/tuples for setup, output and cleanup. Input
  accepts one channel. Batch operations are sequential, not atomic.

Pull-down, RPi.GPIO PWM/frequency objects, edge events and callbacks are
not supported. For analogue input and provider-defined PWM duty, use
the separate native or Arduino-facing PyPinBridge API. Applications
that rely on these features or exact local GPIO timing require changes
beyond the import.

The facade accepts one configured PinBridge connection at a time. On an
ambiguous communication failure, the client requires explicit recovery;
it does not replay mutations or automatically restore old channel state.

## Run the examples and hardware tests

Install the package from PyPI in your chosen virtual environment:

```sh
python -m pip install PyPinBridge
```

See [Getting started](GETTING_STARTED.md) for source installation.
With the Minimal sketch uploaded, edit the example TOML's port and run
from the root of the extracted source archive or repository checkout:

```sh
python examples/pi_gpio/pi_gpio.py examples/pi_gpio/minimal.toml
python examples/pi_gpio/pi_gpio.py examples/pi_gpio/minimal.toml --board
```

For the repeated blink and interactive input verification, use:

```sh
python tests/rpi_gpio.py --port /dev/ttyUSB0 --check-input
```

The BCM and BOARD blink and switch-input tests were confirmed on
the actual Raspberry Pi and Nano during 1.1.0 acceptance. See the
shared [validation record](https://github.com/topquark22/PinBridge/blob/main/docs/VALIDATION.md)
for the recorded versions and the [README](../README.md#tests)
for other test scripts and diagnostics.

## API reference

All the functions below are available from the module
`pypinbridge.GPIO`. Their GPIO signatures follow the supported
RPi.GPIO subset; configure and close are PyPinBridge additions.

| Function | Behavior |
|---|---|
| `configure(client=None, **kwargs)` | Use an existing PinBridge instance or create one with connection keywords; close the current connection before reconfiguring |
| `setmode(mode)` | Select BCM or BOARD; call cleanup() before changing modes |
| `getmode()` | Return the selected mode, or None |
| `setup(channel, direction, pull_up_down=PUD_OFF, initial=None)` | Establish setup binding; invoke MODE only for configurable resources |
| `input(channel)` | Read one setup channel with READ capability; return 0 or 1 |
| `output(channel, value)` | Write a configured output |
| `cleanup(channel=None)` | Clean up selected bindings, or all bindings and numbering mode |
| `setwarnings(enabled)` | Accept a boolean preference; no-op for this remote facade |
| `close()` | Close the underlying connection and clear bindings and numbering mode |

Except for getmode and input, these functions return None on success.
setup, output and cleanup accept a single channel or a nonempty list
or tuple of unique integer channels. setup accepts one direction
and pull selection for the entire batch. initial and output value
accept a single logic level (broadcast) or a matching list/tuple of
levels; initial may be None to omit initialization. Boolean or integer
0/1 levels are accepted. Pull configuration and initial values apply
only to inputs and outputs respectively. A conflicting direction/pull
setup on an existing valid binding requires cleanup first.

The facade's BCM, BOARD, IN, OUT, HIGH, LOW, PUD_OFF and PUD_UP
constants are intended for use with these functions, not as wire values
or native Mode values. PUD_DOWN is defined but unsupported.
PWM, add_event_detect, add_event_callback, remove_event_detect,
event_detected, wait_for_edge and gpio_function raise
UnsupportedOperationError. Native ADC/PWM use the separate named API,
not the RPi.GPIO facade.

If the application also uses the native API, pass the same client to
GPIO.configure(client). Native mutations of a mapped resource and
application callbacks can invalidate setup bindings. Reconfigure those
bindings with GPIO.setup before input/output. GPIO.close closes the
shared client as well. To recover from a communication fault, explicitly
reconnect the shared bridge or close the facade before setting up again;
do not assume outputs have reverted.

## BOARD to BCM translation

The facade uses the standard 40-pin header's GPIO numbering convention
to translate logical BOARD numbers to BCM keys in the configuration.
Power and ground pins are not GPIO channels. This is a logical
translation only, and does not imply that every channel has been
registered or mapped.

| BOARD | BCM | BOARD | BCM |
|---:|---:|---:|---:|
| 3 | 2 | 23 | 11 |
| 5 | 3 | 24 | 8 |
| 7 | 4 | 26 | 7 |
| 8 | 14 | 27 | 0 |
| 10 | 15 | 28 | 1 |
| 11 | 17 | 29 | 5 |
| 12 | 18 | 31 | 6 |
| 13 | 27 | 32 | 12 |
| 15 | 22 | 33 | 13 |
| 16 | 23 | 35 | 19 |
| 18 | 24 | 36 | 16 |
| 19 | 10 | 37 | 26 |
| 21 | 9 | 38 | 20 |
| 22 | 25 | 40 | 21 |

See [Configuration](CONFIGURATION.md) for all mapping fields,
[Errors and recovery](ERRORS.md) for partial operations,
and the [documentation index](README.md) for the other APIs.
