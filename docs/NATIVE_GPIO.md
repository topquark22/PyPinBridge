# Native and Arduino GPIO APIs

[Documentation index](README.md)

The native API and Arduino-style API expose registered resources, not
arbitrary Arduino pins. Use resource names from the sketch's catalogue
(e.g. "led"), not Arduino pin numbers or Raspberry Pi channel numbers.
The sketch owns pin allocation, wiring, modes and callbacks.

## Native GPIO

```python
from pypinbridge import PinBridge, Capability

with PinBridge(port="/dev/ttyUSB0",
               expected_app="Minimal", expected_appver="1.0.0") as bridge:
    gpio = bridge.gpio
    for name, resource in gpio.resources().items():
        if resource.caps & Capability.READ:
            print(name, gpio.read(name))
    gpio.write("led", 1)
    gpio.write("led", 0)
```

In the Minimal sketch, switch and led are fixed-function resources.
There is no need to set a mode on either.

| Native member | Arguments and result |
|---|---|
| `resources(refresh=False)` | Read-only name to ResourceInfo mapping |
| `setup(name, mode, initial=None)` | Invoke MODE; optional initial digital output value; returns None |
| `read(name)` | Digital read; returns integer 0 or 1 |
| `write(name, value)` | Digital write; accepts bool or integer 0/1; returns None |
| `analog_read(name)` | ADC callback; returns normalized integer 0–1023 |
| `pwm(name, duty)` | PWM callback; integer duty 0–255; returns None |
| `release(name)` | Invoke RELEASE; returns None |
| `cleanup(names)` | Explicitly release one name or an iterable of unique names; returns None |

Names are case-sensitive, 1–24 ASCII characters long, starting with an
alphanumeric character; subsequent characters can also be underscore,
period or hyphen. There is no translation to physical pins.

## Modes and capabilities

Import Mode and Capability from `pypinbridge`.

| Mode | Value | Required capability |
|---|---:|---|
| INPUT | 0 | MODE_INPUT |
| INPUT_PULLUP | 1 | MODE_INPUT_PULLUP |
| OUTPUT | 2 | MODE_OUTPUT |

Only call setup when the resource advertises the appropriate mode
capability. An initial level is allowed only for OUTPUT. Omitting it
leaves initialization to the mode handler/firmware contract; it does
not guarantee preservation of the previous electrical state.

A ResourceInfo record's caps field is a Capability IntFlag. Combine
tests with bitwise operations.

| Capability | Bit value | Supported operation |
|---|---:|---|
| READ | 1 | Digital read |
| WRITE | 2 | Digital write |
| ANALOG | 4 | ADC read |
| PWM | 8 | PWM duty |
| MODE_INPUT | 16 | Configure input |
| MODE_INPUT_PULLUP | 32 | Configure input with pull-up |
| MODE_OUTPUT | 64 | Configure output |
| RELEASE | 128 | Explicit release |

Capability advertisement does not guarantee the current mode is correct.
The sketch may reject an operation because the resource is not
configured, is in the wrong mode or is busy. Native calls do not
implicitly configure pins or maintain an independent mode state.

For a hypothetical configurable resource "out", a digital operation
would look like the following, provided the connected sketch has
registered the indicated capabilities:

```python
from pypinbridge import Mode, PinBridge

with PinBridge(port="/dev/ttyUSB0") as bridge:
    gpio = bridge.gpio
    gpio.setup("out", Mode.OUTPUT, initial=0)
    gpio.write("out", 1)
    gpio.write("out", 0)
```

## Arduino-style API

`bridge.arduino` offers equivalent familiar function names. The first
argument is still a registered *name*, not a pin number.

| Arduino-style member | Native equivalent |
|---|---|
| `pinMode(name, mode, initial=None)` | setup |
| `digitalRead(name)` | read |
| `digitalWrite(name, value)` | write |
| `analogRead(name)` | analog_read |
| `analogWrite(name, duty)` | pwm |
| `release(name)` | release |
| `cleanup(names)` | cleanup |

INPUT, INPUT_PULLUP, OUTPUT, HIGH and LOW are available on the Arduino
view and from the `pypinbridge.arduino` module. They have the same
semantics as native Mode values and logic levels. The two interfaces
have the same capabilities, return values and error handling.

```python
from pypinbridge import PinBridge
from pypinbridge.arduino import HIGH, LOW

with PinBridge(port="/dev/ttyUSB0",
               expected_app="Minimal", expected_appver="1.0.0") as bridge:
    arduino = bridge.arduino
    arduino.digitalWrite("led", HIGH)
    print(arduino.digitalRead("switch"))
    arduino.digitalWrite("led", LOW)
```

ADC values are normalized by the provider to 0–1023; the client does
not convert them to volts. PWM uses 0–255 duty, not a voltage or
frequency setting. Actual resolution, reference voltage, frequency
and output behavior are properties of the sketch and hardware.
For sketch-local operations such as a debounced input, a resource
callback can return the processed value. No Python polling mechanism
is required to implement the debounce itself.

## Release and mixing interfaces

Release is optional, and its behavior is defined by the sketch.
Native cleanup requires explicit resource names, validates all selected
RELEASE capabilities first, then issues sequential requests. A failure
after some releases raises PartialOperationError; it is not an atomic
batch. The fixed Minimal resources do not need or advertise release.

Close and reconnect do not release resources. Output values may persist.
An explicit write or release is required to request a change.

The native and Arduino views share one connection and catalogue. A
native mutation can invalidate the RPi.GPIO facade's corresponding
setup binding; sketch methods and custom callbacks may invalidate
all its bindings. Perform the appropriate GPIO.setup again before
using the facade. After reconnect, acquire fresh native/Arduino
handles. See [RPi.GPIO compatibility](RPI_GPIO.md) and
[Errors and recovery](ERRORS.md).
