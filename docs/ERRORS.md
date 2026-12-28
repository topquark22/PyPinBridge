# Errors and recovery

[Documentation index](README.md)

Import the library's public exceptions from `pypinbridge`. They derive
from PinBridgeError so an application can catch them consistently.
The library's ConnectionError is a separate type from Python's
built-in ConnectionError.

## Exception reference

| Exception | Meaning |
|---|---|
| PinBridgeError | Base class for library errors |
| ConfigurationError | Invalid local configuration, identity mismatch or invalid arguments (also ValueError) |
| UnsupportedOperationError | Missing resource, capability, method, service or compatibility operation |
| ConnectionError | Connection unavailable or stale handle |
| RequestTimeoutError | A bounded transaction timed out (subclass of ConnectionError) |
| ProtocolError | Invalid response, session token or discovery result |
| ManagementError | SMP management error |
| ServiceError | SMP grouped service error |
| SessionLostError | NO_SESSION, a ServiceError requiring recovery |
| PartialOperationError | A sequential batch encountered a failure |

A local argument validation error generally means that the intended
callback was not dispatched; discovery may already have taken place.
Do not assume a remote failure left hardware unchanged.

Every PinBridgeError exposes:

- `context`: a RequestContext record, if available, with group,
  command, operation, sequence, and optional resource and method.
- `outcome_unknown`: a conservative indication that the result of
  an operation may be uncertain.

Remote errors additionally expose `code` (also `rc`) and `symbol`
(None if no known symbolic mapping). ServiceError exposes `group`
(also `error_group`). Preserve numeric codes for application-specific
errors rather than assuming every code has a predefined symbol.

## Recognized SMP errors

| Management code | Symbol |
|---:|---|
| 3 | INVALID |
| 5 | NOT_FOUND |
| 7 | MESSAGE_SIZE |
| 8 | NOT_SUPPORTED |
| 12 | VERSION_TOO_OLD |
| 13 | VERSION_TOO_NEW |

| GPIO group 64 code | Symbol |
|---:|---|
| 1 | BAD_RESOURCE |
| 3 | UNSUPPORTED |
| 4 | BAD_MODE |
| 5 | BAD_VALUE |
| 6 | NOT_CONFIGURED |
| 7 | WRONG_MODE |
| 8 | FAILED |
| 9 | BUSY |

Metadata group 65 code 1 is NO_SESSION. Methods group 66 code 1 is
BAD_METHOD. Other codes can be defined by the application or protocol;
see the firmware's specification. A normal remote error does not by
itself require a new session, except for NO_SESSION. The client
conservatively marks ManagementError and ServiceError outcomes unknown.

## Handling a failed operation

A timeout can mean the command never reached the board, that the
callback ran but the acknowledgement was lost, or that the response
arrived too late. An invalid response also cannot establish the outcome.
Do not repeat writes blindly.

```python
from pypinbridge import PinBridge, PinBridgeError

with PinBridge(port="/dev/ttyUSB0") as bridge:
    try:
        bridge.gpio.write("led", 1)
    except PinBridgeError as exc:
        print(type(exc).__name__, exc)
        print("Uncertain result:", exc.outcome_unknown)
        print("Connection state:", bridge.state)
        raise
```

The example reports the error and stops; the context manager closes
the serial connection. It does not restore the output. For equipment
that can cause harm if a command is lost, implement independent safety
behavior in the sketch or hardware rather than relying on Python
cleanup.

## Reconnect explicitly

When an established connection encounters a protocol error, transport
failure, timeout, stale session or interrupted transaction, the bridge
marks the session NEEDS_RESYNC and rejects ordinary operations.
Failures during initial connect (startup/discovery) instead close the connection. After
investigating the failure, reconnect explicitly:

```python
from pypinbridge import ConnectionState, PinBridge, PinBridgeError

bridge = PinBridge(port="/dev/ttyUSB0")
try:
    bridge.connect()
    try:
        bridge.gpio.write("led", 1)
    except PinBridgeError:
        if bridge.state is ConnectionState.NEEDS_RESYNC:
            bridge.reconnect()
            # Check application state before any further writes.
        raise
finally:
    bridge.close()
```

The example reconnects only after a fault, then propagates the original
exception if reconnection succeeds; it does not retry the write. In a
real application, decide whether reconnecting is appropriate (opening
serial can reset the board). Reconnect creates a fresh session without replaying commands or restoring old outputs. Acquire
new native/Arduino, RPC and custom service handles; repeat required
RPi.GPIO setup. If using the module facade alone, close it, then
set the numbering mode and perform setup again. If sharing a bridge
via GPIO.configure, reconnect that client and re-establish bindings.

## Partial operations

A list/tuple of compatibility GPIO channels, or native cleanup over
several resources, is processed sequentially after local validation.
If dispatch of an item fails, PartialOperationError reports:

- `completed`: tuple of earlier acknowledged names/channels.
- `failed`: the resource name or channel where failure occurred.
- `cause`: the original PinBridgeError.

Facade scalar operations may raise the original error directly; batch
operations report the completed items. No rollback is attempted.
Completed items may have changed state, the failed item's outcome may
be uncertain, and subsequent items were not attempted. Recovery must
be application-specific.

See [Troubleshooting](TROUBLESHOOTING.md) for practical diagnostics.
