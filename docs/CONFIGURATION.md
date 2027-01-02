# Configuration

[Documentation index](README.md)

Specify a port directly, or use a TOML configuration file. Only
registered resource names cross the wire. There is no default port,
Arduino pin mapping or automatic selection of a controller.

## Configuration precedence

`PinBridge(port="COM3")` requires no file. For reusable settings use:

```python
from pypinbridge import PinBridge

bridge = PinBridge(config="examples/pi_gpio/minimal.toml", port="/dev/ttyUSB0")
```

Explicit non-None constructor arguments override selected TOML values.
An explicit `config` path takes precedence over the
`PYPINBRIDGE_CONFIG` environment variable. Unspecified values use the
defaults below. An explicit `mapping` replaces the entire file mapping
rather than merging it. The port must be supplied by one of these
mechanisms. Constructing the object validates configuration but opens
no serial port.

## TOML format

The following is a complete mapping for the Minimal sketch, equivalent
to [examples/pi_gpio/minimal.toml](../examples/pi_gpio/minimal.toml) with a Linux port:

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

The only top-level tables are connection, device and gpio. Unknown
settings are rejected. The device and GPIO sections are optional if
you only need the native or Arduino-style GPIO API, or custom services. Named method
calls still require explicit application identity confirmation.

## Connection settings

All time values are in seconds. The fields are also constructor keyword
arguments and are exposed as the immutable `bridge.settings`
(ConnectionSettings record).

| Field | Default | Meaning / permitted range |
|---|---|---|
| port | Required | Non-empty serial port string |
| baudrate | 115200 | Positive integer; must match firmware (current Nano 115200) |
| request_timeout | 0.5 | Positive finite per-transaction timeout |
| startup_timeout | 5.0 | Positive finite startup budget |
| discovery_timeout | 10.0 | Positive finite discovery budget |
| boot_delay | 2.0 | Nonnegative finite wait after opening serial; less than startup_timeout |
| max_packet_size | 4096 | Host packet size limit, 64–65533 bytes |
| max_groups | 256 | Discovery limit, 3–65535 groups |
| max_resources | 255 | GPIO discovery limit, 1–255 |
| max_methods | 255 | Named method discovery limit, 1–255 |

These upper bounds are host-side validation limits, not promises about
controller capacity. The advertised controller buffer size and effective
request limit are available as `bridge.capacity` after connection.
The current classic Nano typically advertises 128 bytes, with an effective
request limit of 124 bytes using the pinned transport. Packet sizes
include the SMP header.

The constructor also accepts `discover_gpio` and `discover_methods`
(booleans, both default True) to defer optional catalogue discovery until
first use (a configured mapping always requires GPIO discovery).
`transport_factory` is an optional injectable transport
factory for testing and advanced integration; these three options are
constructor-only, not TOML fields.

## Application identity

The device table's `app` and `appver` identify the exact sketch contract
expected. Both must be supplied together. In Python, use the corresponding
`expected_app` and `expected_appver` keywords.

For the RPC-only interface, `RPC(app=..., appver=...)` accepts the
same identity using shorter keyword names. It also reads the same TOML
configuration, so `with RPC() as rpc:` works when the port and identity
are provided in the environment-selected file. See
[Sketch services](SKETCH_SERVICES.md).

The identity is verified on connection. A mapping requires an expected
application and version. Named method calls also require explicit
confirmation of identity before execution. If exploring a sketch without
a mapping, inspect `bridge.application_info` and explicitly confirm the
known contract with `bridge.expect_application(app, appver)`. Do not
automatically accept whatever version happens to be connected.

An explicit application identity is independent of the client package
version, firmware library version and custom service major/minor version.
If the sketch has no explicit identity, PinBridge reports its default
name and library version instead. See the shared
[compatibility policy](https://github.com/topquark22/PinBridge/blob/main/docs/COMPATIBILITY.md).

## Mapping Pi channels

Each mapping key is a BCM number from 0 to 27. BOARD numbers are
translated to BCM at runtime, so you do not write a second mapping.
Each resource name is unique and exactly matches a registered name.
Names contain 1–24 ASCII characters: first alphanumeric, then
alphanumeric, underscore, hyphen or period.

| kind | Required sketch behavior | pull field |
|---|---|---|
| fixed-input | Already configured digital input, READ capability | Required: off or up |
| fixed-output | Already configured digital output, WRITE capability | Omit |
| configurable | Declared mode and digital capabilities for requested direction | Omit; selected by GPIO.setup |

For each entry choose a cleanup policy:

- `local-only`: clear local setup bookkeeping without changing hardware.
- `release`: invoke the registered RELEASE callback; requires RELEASE
  capability. The sketch defines the electrical effect.

A fixed resource does not require a MODE callback. The facade validates
the catalogue against the declared semantics; it cannot independently
verify wiring or actual electrical state.

The same mapping may be supplied programmatically:

```python
from pypinbridge import MappingEntry, PinBridge

bridge = PinBridge(
    port="/dev/ttyUSB0",
    expected_app="Minimal",
    expected_appver="1.0.0",
    mapping={
        17: MappingEntry(name="switch", kind="fixed-input",
                         pull="up", cleanup="local-only"),
        18: MappingEntry(name="led", kind="fixed-output",
                         cleanup="local-only"),
    },
)
```

Plain dictionaries with the same fields are accepted as mapping entries.
`bridge.mapping` is a read-only mapping of BCM integers to immutable
MappingEntry records. The native and Arduino-style interfaces do not
require or use the Pi mapping.

## Selecting a configuration without application code changes

In bash:

```sh
export PYPINBRIDGE_CONFIG="$PWD/examples/pi_gpio/minimal.toml"
```

In PowerShell:

```powershell
$env:PYPINBRIDGE_CONFIG = "$PWD\examples\pi_gpio\minimal.toml"
```

Edit the example to select the actual port before running your program.
The RPi.GPIO facade can use the environment-selected configuration
automatically. See [RPi.GPIO compatibility](RPI_GPIO.md) for lifecycle
and usage.
