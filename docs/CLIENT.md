# Client API

[Documentation index](README.md)

The public entry point is `pypinbridge.PinBridge`. Each instance manages
one serial connection, one discovered controller and one logical session.
The API is synchronous and serializes operations across threads.
For RPC-only programs, `pypinbridge.RPC` provides a context manager
that owns a PinBridge instance and returns its named-method proxy;
see [Sketch services](SKETCH_SERVICES.md).

## Creating and connecting

```python
from pypinbridge import PinBridge

bridge = PinBridge(port="/dev/ttyUSB0")
try:
    bridge.connect()
    print(bridge.device_info)
    print(bridge.application_info)
    print(bridge.services())
finally:
    bridge.close()
```

Construction loads configuration without opening the port. Use
`with PinBridge(...) as bridge:` for automatic connect/close.
`connect()` returns the instance and is idempotent while READY.
`close()` returns None; it is safe to call without an open connection.

Full constructor parameters and defaults are described in
[Configuration](CONFIGURATION.md). The port may be positional; the
remaining parameters are keyword-only.

## Discovery and connection states

| State (ConnectionState member) | Meaning |
|---|---|
| CLOSED | No open client session |
| CONNECTING | Opening serial, waiting for boot, synchronizing |
| DISCOVERING | Reading metadata and contracts and establishing session |
| READY | Ordinary API calls permitted |
| NEEDS_RESYNC | Communication or protocol fault; explicit recovery required |

Connection synchronizes via SMP echo, reads packet capacity,
controller/sketch metadata and supported services, establishes a fresh
session and discovers optional catalogues by default. It validates
the configured application identity and mapping when applicable.
Opening a port can reset some boards, which is why the default boot
delay is two seconds. Discovery does not invoke GPIO or sketch callbacks.

Connection requires standard SMP groups 0 and 10 and the metadata
contract (`org.pinbridge.metadata`, group 65, major 2). Optional GPIO
and method contracts are checked when discovered or used (majors 2
and 1 respectively). Built-in contracts accept compatible newer minor
versions. The `lib` field identifies the firmware release but is not
compared to the Python package version. Custom service lookup checks
contract name, exact major and minimum minor; application identity,
when required or explicitly configured, is checked separately and
exactly. See the shared [compatibility policy](https://github.com/topquark22/PinBridge/blob/main/docs/COMPATIBILITY.md).

## Public properties and methods

| Member | Description |
|---|---|
| `state` | Current ConnectionState |
| `settings` | Immutable ConnectionSettings record |
| `mapping` | Read-only BCM mapping |
| `generation` | Local session generation, used to detect stale handles |
| `device_info` | Immutable DeviceInfo record |
| `application_info` | Immutable ApplicationInfo record |
| `capacity` | Immutable PacketCapacity record |
| `services()` | Read-only group ID to ServiceInfo mapping |
| `gpio` | Native named GPIO interface |
| `arduino` | Arduino-style interface wrapping native GPIO |
| `rpc` | Session-bound named-method proxy, e.g. `bridge.rpc.getThreshold()` |
| `methods(refresh=False)` | Read-only registered method catalogue |
| `call(name, arguments=None)` | Invoke registered sketch method; return dictionary |
| `expect_application(app, appver)` | Explicitly confirm exact sketch contract |
| `service(name, *, major, minor=0, group=None)` | Resolve a registered custom service |
| `connect()` | Open and discover; return the client |
| `close()` | Close transport without invoking callbacks |
| `reconnect(port=None)` | Close/open and rediscover; return the client |

State, settings, mapping and generation can be accessed without a READY
connection. The other discovery properties and ordinary operations require
READY. GPIO and method catalogues are cached in a session; request a
refresh explicitly when needed. A changed catalogue within an existing
session is a protocol fault. If the methods service is absent,
`methods()` returns an empty mapping. Using an unavailable service
raises UnsupportedOperationError.

## Discovery records

The public immutable record types are exported from `pypinbridge`:

| Type | Fields |
|---|---|
| DeviceInfo | `arch`: controller architecture; `lib`: PinBridge library version |
| ApplicationInfo | `app`: sketch identity; `appver`: sketch version |
| ServiceInfo | `group`: group ID; `name`, `major`, `minor`: contract metadata (None for standard SMP groups) |
| ResourceInfo | `name`: registered name; `caps`: Capability flags |
| MethodInfo | `name`: registered name; `ops`: MethodOperation.READ or WRITE |
| PacketCapacity | `buf_size`: advertised packet bytes; `buf_count`: advertised buffer count; `request_limit` and `response_limit`: effective byte limits |

For example, inspect the actual contract rather than guessing names:

```python
from pypinbridge import PinBridge

with PinBridge(port="/dev/ttyUSB0") as bridge:
    for group, info in bridge.services().items():
        print(group, info)
    for name, resource in bridge.gpio.resources().items():
        print(name, resource.caps)
    for name, method in bridge.methods().items():
        print(name, method.ops)
    print(bridge.capacity)
```

This example assumes the controller registers the GPIO contract.
See [Native and Arduino GPIO](NATIVE_GPIO.md) for capabilities
and [Sketch services](SKETCH_SERVICES.md) for method/service resolution.

## Session recovery and ownership

A timeout, invalid reply, lost session or disconnected transport may
leave an operation's result unknown. The client will require explicit
recovery rather than silently reissuing a write. When the application is
ready to recover, call `bridge.reconnect()`, optionally with a new port.
This rediscovers the configured controller and creates a new logical
session; retrieve new GPIO, RPC and custom service handles and repeat
any needed compatibility setup. Even if reconnect succeeds, it does not
restore prior output values, modes or application state.

Context-manager exit and close do not invoke RELEASE or any other
callback. A new logical session is not a hardware reset. Use explicit
application-defined operations to put equipment in its intended state.
If communication is lost, do not assume it has reached that state.

Only one program should own a serial port at once. Use
`GPIO.configure(bridge)` if a program wants to share the same instance
with the RPi.GPIO facade, rather than opening the same port twice.
The facade's close then closes that shared instance.

Requests are serialized but a multi-request sequence is not a hardware
transaction. Do not use Python host timing over serial as a substitute
for sketch-local real-time control. See [Errors and recovery](ERRORS.md).
