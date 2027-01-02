# PyPinBridge documentation

PyPinBridge is a synchronous Python client for [PinBridge](https://github.com/topquark22/PinBridge).
The sketch owns the hardware and explicitly registers the GPIO resources
and application methods it exposes. All three GPIO interfaces address
the same remote resources over SMP serial.

## User guides

| Guide | Contents |
|---|---|
| [Getting started](GETTING_STARTED.md) | Firmware, Python installation, serial ports and the first blink |
| [Configuration](CONFIGURATION.md) | TOML, connection settings, application identity and BCM mappings |
| [Client API](CLIENT.md) | Connection lifetime, discovery, metadata and reconnection |
| [Native and Arduino GPIO](NATIVE_GPIO.md) | Named GPIO operations, modes, capabilities, ADC and PWM |
| [RPi.GPIO compatibility](RPI_GPIO.md) | Migrating existing programs, BCM/BOARD and supported calls |
| [Sketch methods and custom services](SKETCH_SERVICES.md) | Calling application callbacks and custom SMP commands |
| [Errors and recovery](ERRORS.md) | Exceptions, uncertain results and partial operations |
| [Testing](TESTING.md) | Automated and physical test procedures |
| [Versioning and compatibility](https://github.com/topquark22/PinBridge/blob/main/docs/COMPATIBILITY.md) | Independent releases and qualified version/platform combinations |
| [Validation record](https://github.com/topquark22/PinBridge/blob/main/docs/VALIDATION.md) | Recorded results and outstanding tests for both libraries |
| [Packaging and releases](PACKAGING.md) | Building, installing and publishing Python distributions |
| [Troubleshooting](TROUBLESHOOTING.md) | Installation, serial connection and GPIO problems |
| [Implementation architecture](ARCHITECTURE.md) | Layers, protocol contracts and developer guidance |

## Choose an interface

- Use `bridge.gpio` for the native named-resource API.
- Use `bridge.arduino` for familiar Arduino-style function names.
- Use `pypinbridge.GPIO` for a supported subset of RPi.GPIO, with an
  explicit mapping from Pi channel numbers to sketch resource names.
- Use `bridge.rpc` (or the dedicated `RPC` client) to call registered
  sketch methods with keyword arguments. `bridge.call()` remains
  available for explicit invocation; `bridge.service()` resolves custom
  SMP services.

These interfaces do not expose unregistered pins or access the host's
native GPIO. They are not independent connections when attached to the
same PinBridge instance.

The documentation covers PyPinBridge 1.1.0, targeting PinBridge GPIO and
metadata contract major 2 and named methods contract major 1.
See the [firmware repository](https://github.com/topquark22/PinBridge)
for sketch registration, electrical wiring and the protocol specification.
The [original design documents](../design/ARCHITECTURE.md) describe the
requirements and proposed architecture; the guides here describe the
implemented library.
