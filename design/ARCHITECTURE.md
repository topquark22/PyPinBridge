# PyPinBridge — Proposed Architecture

**Status:** Original design baseline; initial implementation is in the
repository. See [README.md](../README.md) for usage and verification status.

See [REQUIREMENTS.md](REQUIREMENTS.md) for scope and acceptance criteria,
and [PROTOCOL_REVIEW.md](PROTOCOL_REVIEW.md) for the reviewed firmware
contract.

## 1. Design principles

A synchronous public API is appropriate for ordinary GPIO applications.
The platform-independent Arduino-facing interface is a first-class entry
point for Python applications on any supported host, not an adjunct to Pi
compatibility. Use a single connection object per controller, with a shared
transaction engine beneath the Arduino-facing interface, RPi.GPIO facade,
named methods and custom services. Keep protocol, serial I/O,
application-defined resource semantics and Pi channel mapping separate.
The implemented private contracts are metadata v2, GPIO resources v2
and named methods v1; reject the obsolete physical-pin v1 interface.

Prefer reuse of an existing independent SMP serial transport/client
(for example smpclient) if it meets the requirements. Isolate it behind
an internal adapter rather than exposing a dependency's models or
exceptions in the public API. The first implementation step is to
qualify that dependency, not to write another complete SMP stack.

Proposed baseline: Python 3.11 or later, an installable distribution named
PyPinBridge and import package pypinbridge, with pyproject.toml packaging,
type annotations and pytest development tests. Python 3.11 permits
standard-library TOML configuration. These are proposals for review, not
claims of verified dependency/platform compatibility or names registered
on PyPI.

## 2. Layering and responsibilities

```text
 Pi-compatible app    Arduino-facing app   Sketch application
 pypinbridge.GPIO     bridge.arduino       bridge.call / bridge.service
        |                       |                    |
 RPi.GPIO facade       Arduino-style API       Method / service clients
 BCM/BOARD mapping     registered names              |
        +-----------------------+                    |
                  Native resource API                |
                          +--------------------------+
                          |
               PinBridge connection/session
               discovery, state, transaction lock
                          |
               SMP request/response engine
               header, CBOR, typed errors
                          |
               SMP serial transport adapter
               framing, CRC, bounded byte stream
                          |
                      USB serial
                          |
                    PinBridge sketch
```

Original proposed logical package layout (the implementation consolidates
some of these responsibilities):

| Module | Responsibility |
|---|---|
| pypinbridge/client.py | Public PinBridge connection; lifecycle, service discovery, session and recovery. Owns shared engine. |
| pypinbridge/_smp.py | Serialize transactions, allocate sequence numbers, validate envelopes, negotiate size, validate error envelopes. |
| pypinbridge/_cbor.py | Bounded codec adapter and CBOR validation; strict wire types, duplicate/trailing item checks. |
| pypinbridge/_transport.py | Transport interface for complete SMP packets; serial adapter/device ownership, bounded I/O, fragment assembly. |
| pypinbridge/models.py | Typed immutable DeviceInfo, ApplicationInfo, ServiceInfo, ResourceInfo, MethodInfo, capabilities and connection status. |
| pypinbridge/errors.py | Stable public exception hierarchy, operation context and remote error codes. |
| pypinbridge/native_gpio.py | Native named-resource GPIO service; declared capabilities and acknowledged operation observations, not remote ownership. |
| pypinbridge/arduino.py | Arduino-facing view of GPIO resource operations by exact registered name; familiar method names, no physical numbering dependency. |
| pypinbridge/mapping.py | BCM/BOARD translation; explicit application-specific resource mapping and fixed-function/cleanup policies. |
| pypinbridge/methods.py | Named method catalogue, operation selection, application contract and bounded argument/result handling. |
| pypinbridge/services.py | Contract resolution, typed generic service invocation, adapters. |
| pypinbridge/config.py | Configuration validation, expected application, resource mapping and explicit connection settings. |
| pypinbridge/GPIO.py | RPi.GPIO-style module facade; delegates to one configured connection and tracks local channel bindings. |

Module names and internal splits may be simplified during implementation.
Do not require a specific Raspberry Pi library or board to import or use
pypinbridge. The Arduino-facing API and native GPIO service share the same
resource catalogue and operation observations, and do not open separate connections. Avoid a second
connection opened by any service adapter.

### 2.1 Dependency qualification

Implementation choice: stock smpclient 7.5.0 / smp 4.3.0 with the
qualified cbor2, pydantic and pyserial versions. See the
[independent qualification](../tests/smpclient/README.md). The client
adapts the stock request/response model API to validate raw responses
strictly, without reproducing SMP framing, CRC or serial transport.
The initial implementation fails closed on corrupt or nonmatching
responses; dependency-internal receive buffering and timing are not
reimplemented. The following is the original qualification plan.

Evaluate smpclient (identified in the PinBridge conformance design) and
its actual dependencies against the reviewed firmware, including:

- SMP version 2, read/write and arbitrary application group/command IDs,
  exact reply correlation and access to group-specific errors.
- Standard console-framed serial transport, 115200 8N1, packet limits
  measured including the SMP header but not length/CRC, fragmentation,
  incremental reads, corruption and reconnection.
- No implicit retry or automatic re-send of mutations; ability to control
  serial timeouts and close/reset parser state.
- Raw or sufficiently validated CBOR access, preserving bytes, booleans,
  indefinite response maps, unknown fields, and duplicate-key detection.
- Compatibility with supported Python versions, Pi/Linux and Windows
  (macOS portability goal), usable synchronous facade or an isolated
  async adapter if necessary, licensing and maintainability.

Retain independently verified SMP functionality when possible. If a client
offers only a suitable serial transport, use that adapter with our own
transaction/service layer. If qualification fails, propose a small
standards-based serial adapter using pyserial and a qualified CBOR codec
(e.g. cbor2 plus strict validation if required), retaining the same
internal interfaces and independent fixtures. Do not select a dependency
merely because its API appears convenient. The exact dependency versions
were initially left open until testing; the qualification outcome is
recorded above.

## 3. Transport interface and transaction engine

The transport adapter accepts a complete already-encoded SMP packet and
writes all framed bytes by a monotonic deadline. It returns a complete
integrity-checked packet (not a service result). It owns serial port
open/close, partial I/O, framing state, local bounded buffers and discard
of stale bytes. The engine handles header construction, CBOR payloads,
SMP correlation, errors and negotiated capacity. Service layers define
schemas. If a reused SMP implementation combines these layers, wrap it
so equivalent responsibilities and guarantees remain testable.

Use a bounded scanner for start/continuation markers, strict Base64 and
CRC checking, length/fragment bounds and expiration. Noise, orphan
continuations, invalid frames and abandoned partial messages cannot
complete a transaction. Do not use unbounded readline or assume the
serial driver's read/write completes in one call. Do not use a trailing
LF as evidence that a full packet arrived.

The engine uses a connection-wide lock covering sequence allocation,
write, response wait, validation and completion, as well as the
associated state/cache update. Multi-step connection setup/recovery and
multi-channel compatibility calls acquire an appropriate connection-level
operation lock or equivalent serialization; no other service interleaves
during a lifecycle transition. Use a non-recursive internal transaction
path under the lock to avoid double-locking. A waiting caller must see
the current connection state before sending.

For each transaction:

1. Require an allowed lifecycle state, supported operation and service
   contract; validate request schema. For stateful calls insert the
   active session token.
2. Encode a single CBOR map, check the full SMP packet length against the
   negotiated capacity, allocate the next sequence modulo 256, and encode
   the eight-byte SMP v2 header. Track expected header and token.
3. Send the packet once. Bound write and read by a shared request
   deadline (rather than extending it for each fragment). If write
   completion is uncertain, assume the command may have reached firmware.
4. Scan for a complete matching response. Discard malformed transport
   frames and stale/nonmatching headers without satisfying the current
   transaction. Record protocol anomalies; if correlation is suspect or
   no valid reply arrives by the deadline, fail and require resync.
5. Validate response header, exact length, one complete CBOR map and
   error schema. Process valid errors even if they omit sid. On successful
   private stateful responses verify the token and required fields; a
   mismatched token cannot satisfy the call. An unexpected matching
   response shape is a protocol failure, not a successful mutation.
6. Only a fully validated success updates acknowledged local cache
   state. Return a typed result or raise a structured exception.

Sequence is correlation, not deduplication; it wraps. A fresh session,
startup input drain and randomized echo protect against stale traffic,
but do not authenticate replies or provide exactly-once guarantees.
There is no request queue inside the firmware.

## 4. Lifecycle and recovery

Proposed connection states:

| State | Meaning |
|---|---|
| CLOSED | No open port or usable session. |
| CONNECTING | Opening port and synchronizing; only bootstrap transactions allowed. |
| DISCOVERING | Reading parameters, device/application metadata and service contracts, establishing session and optional resource/method discovery. |
| READY | Verified session and service catalogue; relevant service clients may operate. |
| NEEDS_RESYNC | Transport/session uncertainty; no ordinary commands permitted. |

Connect is synchronous and bounded. A failure during initial connect
closes the port and discards incomplete discovery. On an established
connection, a communication failure marks NEEDS_RESYNC (and closes a
failed transport when necessary); preserve diagnostic context rather than
pretend the device is idle or safe.

### 4.1 Connect procedure

1. Validate explicit port and settings, then open serial in 115200 8N1,
   no flow control. Exclusive access where supported; handle busy,
   missing or permission-denied devices. Opening may reset the Nano via
   DTR. Do not deliberately pulse reset by default. Allow configurable
   bootloader delay, discard stale bytes and reset local parser.
2. Use standard OS echo (group 0 command 0/read) with a fresh
   `secrets.token_hex(8)` value, accepting only a matching response
   header and exact echo. Retry bootstrap synchronization within a
   startup deadline, using new echo values; allow outstanding partial
   framing to expire (1000 ms current firmware) or send a new valid
   start marker. No ordinary commands before synchronization.
3. Read group 0 command 6, validate positive buf_size and buf_count
   sufficient for the bounded bootstrap commands, and clamp capacity
   to the local configured bound. buf_count does not enable pipelining.
4. Enumerate group count and IDs by index; require groups 0, 10 and 65.
   Query group 65 command 2 for group 65 itself and require the
   org.pinbridge.metadata contract major=2 **before** reading device
   and application information or creating the session. Read arch/lib
   and app/appver. Verify any configured expected application identity
   and version (exact match initially), then check identities and versions
   of requested private services. GPIO group 64 (org.pinbridge.gpio v2)
   and named methods group 66 (org.pinbridge.methods v1) are independently
   optional. Query other private groups for their contract metadata;
   unsupported required services/major versions fail closed. Library
   version is diagnostic; neither architecture nor release identifies
   a physical board.
5. Establish `secrets.token_bytes(8)` with group 65 command 3/write and
   verify the exact token. Do not reuse a prior session. If establishment
   fails, do not send private stateful commands; start a fresh explicit
   synchronization rather than blindly replaying the write.
6. For required GPIO, read resource count and each descriptor by index;
   validate names, uniqueness, field types and capability masks. For
   required named methods, read method count and each name/ops by index;
   validate unique names, ops exactly 1 or 2. An advertised group with
   zero entries is inconsistent with the reviewed firmware. Store
   separate catalogues keyed by exact names. Indices are not operation
   identifiers. Verify application identity/version and the explicit
   mapping before enabling the Pi facade. Unknown or unavailable optional
   services need not disable unrelated compatible services.
7. Transition READY. Publish a coherent discovery snapshot. Do not invoke
   MODE, WRITE, RELEASE, named methods or custom commands automatically.

The proposed ordinary request deadline is 500 ms and startup budget
5 s, both configurable. Bootloader delay and all bootstrap retries
consume the startup budget; discovery may use a separately configurable
total budget (proposed 10 s) because it involves many sequential
requests. Use per-request limits within the applicable total budget.
Set explicit host bounds for maximum packet size, group count and
resource and method counts; the current Nano defaults are 128 bytes,
up to 9 groups, 8 resources and 4 methods. Proposed generic local bounds
are 4096 packet bytes, 256 groups and 512 resource or method descriptors
per catalogue, configurable subject to protocol ranges. Do not blindly
allocate according to device-supplied counts.

Native USB reenumeration may alter the port name. An explicit reconnect
can accept a new port, or resolve a configured stable OS device
identifier uniquely. Never silently switch to an arbitrary similarly
named device.

### 4.2 Cache and provider state

Distinguish immutable discovery snapshots (for the current connection
generation), acknowledged call observations and compatibility-local
channel bindings. The server stores no modes, pulls, pin claims,
reservations or output state. A resource may be shared by the sketch,
or multiple distinct resource names may refer to the same underlying
hardware. Only the provider knows that relationship. Avoid inventing
a host mirror of hardware state or an ownership protocol.

Native named operations validate local arguments, descriptor names,
capabilities and response schemas. READ/WRITE/ANALOG/PWM may operate
on a fixed resource with no MODE; no client-inferred mode prerequisite
is imposed. A provider may reject a request as NOT_CONFIGURED or
WRONG_MODE, or report other errors after side effects. A successful
MODE records an acknowledged configuration request, not a claim or
guarantee that the sketch has not subsequently changed state. WRITE,
PWM and RELEASE record acknowledgements but do not imply other callback
effects. A failed callback may leave state unknown; do not assume an
error (including BUSY) authorizes a retry.

Invalidate session-scoped service and method handles, channel bindings
and discovery validity on disconnection, timeout, suspected reset,
invalid matching reply or NO_SESSION. Retain prior observations only as
diagnostic history, clearly stale. Give each successful connect a new
generation; old handles must reject rather than target a potentially
different sketch/group or resource. On explicit recovery, repeat the
handshake and discovery; do not replay setup, method calls or cleanup.
A previously driven output may remain active after port closure. A new
session, discovery and firmware begin/end do not invoke callbacks.
A physical reset can independently affect hardware. Applications must
explicitly reconcile state with the provider.

### 4.3 Cleanup and connection closure

The native API offers release(name) and explicit cleanup(names), a
sequence of user-selected RELEASE operations. Validate all selected
names and RELEASE capabilities before sending anything; collect
acknowledgements and report partial completion. A RELEASE calls a
registered provider; it does not remove a registration, promise high
impedance, or guarantee repeatability. There is no global GPIO RESET
and no automatic release-all based on discovered names.

The compatibility facade tracks its own local setup bindings (direction,
pull, selected name and cleanup policy) for the current generation.
Local-only cleanup drops a binding without sending any callback.
When a configured cleanup policy is "release", require RELEASE
capability and invoke exactly once per selected binding; remove it
only on success and report partial completion or unknown outcome.
Neither kind of cleanup implies a safe hardware state. Coordinate
overlapping native/compatibility operations on the same mapped name
through the connection; a native mutation may invalidate the facade's
local configuration knowledge. The host cannot infer physical aliasing
between distinct names. Multi-channel operations are not atomic.

Closing the port is separate from cleanup, and context-manager exit
closes only. Do not send hidden configuration/cleanup callbacks or
suppress cleanup failures. A caller needing a coordinated shutdown
invokes a documented provider method or releases selected supported
resources while ready, before close. After a communication fault,
close can succeed without any guarantee about resource state.

## 5. Proposed public API

Signatures and examples below describe the public API design; see the
README for the implemented interfaces and examples. The Arduino-facing
interface is independent of the RPi.GPIO facade and its configuration;
a Python program may also call
sketch-defined services through the same PinBridge connection.

### 5.1 Connection and native resources

```python
from pypinbridge import PinBridge

# PinBridge examples/minimal registers "switch" and "led".
with PinBridge(port="/dev/ttyUSB0") as bridge:
    print(bridge.device_info, bridge.application_info)
    gpio = bridge.gpio
    print(gpio.resources())             # descriptors keyed by name
    level = gpio.read("switch")
    gpio.write("led", level)
```

Proposed PinBridge constructor stores configuration only;
`connect()` opens/handshakes and `__enter__` calls it.
`close()`, `reconnect()`, `device_info`, `application_info`,
`services()`, `service(...)`, `methods()`, `call(...)`, `gpio`,
`arduino` and connection state are public. Native gpio has
`resources(refresh=False)`, `setup(name, mode, initial=None)`,
`read(name)`, `write(name, value)`, `analog_read(name)`,
`pwm(name, duty)`, `release(name)` and `cleanup(names)`.
The output initial value is optional only for OUTPUT MODE.
ResourceInfo contains name and caps; MethodInfo contains name and ops.
All resource methods use the exact case-sensitive registered name.
Do not translate arbitrary numeric pins or treat any string as an alias
unless that exact name was registered.

Optional independent GPIO and method discovery can be disabled (e.g.,
discover_gpio=False) and performed lazily when the corresponding API
is first requested. Required services, and any mapping or expected
application metadata, must be verified before dispatch.

### 5.2 Arduino-facing API

A normal Python program can access sketch-defined GPIO resources directly
without a Pi mapping. For example on Windows with a Nano running Minimal:

```python
from pypinbridge import PinBridge

with PinBridge(port="COM3") as bridge:
    arduino = bridge.arduino
    arduino.digitalWrite("led", arduino.digitalRead("switch"))
```

No pinMode is needed or supported by these two resources. The
`bridge.arduino` property provides an Arduino-style view of
`bridge.gpio`, with pinMode, digitalRead, digitalWrite, analogRead,
analogWrite, release and cleanup(names); no reset(). The same Mode enum
(INPUT, INPUT_PULLUP, OUTPUT) is available when a resource advertises
the corresponding configure callback. For example, on a different,
explicitly registered configurable resource named "channel":

```python
from pypinbridge import Mode

arduino.pinMode("channel", Mode.OUTPUT, initial=0)
arduino.digitalWrite("channel", 1)
arduino.release("channel")  # only if RELEASE is declared
```

The method names are conveniences; all inputs are resource-name strings,
not physical pin IDs or index values. analogRead is normalized 0–1023,
analogWrite is provider duty 0–255 (not DAC output or arbitrary
frequency). The provider decides state constraints, hardware operation
and PWM implementation, not the host. This facade shares the native
catalogue, engine and observations and requires no Pi profile.

### 5.3 Compatibility facade

After external configuration explicitly mapping BCM 17 to "switch"
and BCM 18 to "led" for Minimal version 1.0.0, a supported application
can use:

```python
import pypinbridge.GPIO as GPIO

GPIO.setmode(GPIO.BCM)
GPIO.setup(17, GPIO.IN, pull_up_down=GPIO.PUD_UP)
GPIO.setup(18, GPIO.OUT)
GPIO.output(18, GPIO.input(17))
GPIO.cleanup()
```

Here setup validates the declared fixed-input and fixed-output semantics
without sending MODE; cleanup drops local bindings without hardware
operations because the example lacks RELEASE. This is not an assertion
that the host configured physical pins or stopped the LED on cleanup.
For configurable resources, setup sends MODE with declared initial
semantics. The mapped fixed-output setup can explicitly WRITE an
initial value when supplied; omission leaves state unchanged. Reject
inconsistent fixed-direction or pull requests rather than simulate a
successful mode change. Do not infer pull or direction from a capability
mask alone.

The module is a singleton facade for one default configured connection.
Import is side-effect free. Either `GPIO.configure(...)` binds an
explicitly configured client (before any channel operations), or a lazy
connection is established at the first operation needing hardware
using external configuration. `setmode` alone need not open serial.
The connection is shared across facade operations; it must not guess
a port when no configuration is available. Provide explicit
`GPIO.close()` for transport shutdown and `GPIO.getmode()`.
Cleaning all facade bindings successfully clears numbering mode;
per-channel cleanup need not clear it. Unsupported features fail
explicitly and never import native RPi.GPIO.
Constants are facade-level symbols; translate to protocol enums
instead of sending their numeric values directly.

### 5.4 Named sketch methods

Using the current named_methods sketch (ThresholdDemo version 1.0.0):

```python
with PinBridge(
    port="/dev/ttyUSB0",
    expected_app="ThresholdDemo",
    expected_appver="1.0.0",
    discover_gpio=False,
) as bridge:
    print(bridge.methods())
    bridge.call("setThreshold", {"value": 42})
    result = bridge.call("getThreshold")
    print(result["value"])
```

`bridge.methods(refresh=False)` returns a discovered method catalogue;
`bridge.call(name, arguments=None)` validates the exact name and
application identity/version against the explicitly configured expected
contract and uses the single discovered operation. For an intentional
interactive invocation, a caller may explicitly set its expected
application contract after inspecting metadata; discovery alone is
not permission or proof of argument semantics. Do not infer schemas
or invoke handlers during discovery. The method descriptor declares
ops=1 for read, ops=2 for write, not a Python type signature.

The client sends group 66 command 2 with the selected operation,
sid, method and explicit flat argument fields; the engine rejects
reserved keys (sid, method, rc, err), unsupported value types, invalid
names and excess fields/bytes. Up to 14 caller fields and 15 result
fields are allowed within the packet limit. A success map stripped
of its verified sid is returned, including {} for a void result.
An adapter for a known application can further validate required
arguments, types, bounds and result fields; raw generic calls require
the caller to follow the method documentation. Preserve group/code,
method name and operation in errors; codes 256–65535 are application
errors, BAD_METHOD is dispatcher code 1. No automatic mutation replay.
This API is independent of GPIO and custom SMP group registration.

### 5.5 Generic application service

```python
with PinBridge(port="/dev/ttyUSB0", discover_gpio=False) as bridge:
    service = bridge.service("org.example.temperature", major=1)
    result = service.read(0, {})
    # If documented by that service:
    service.write(1, {"threshold": 300})
```

The example contract is hypothetical, not a built-in firmware service.
The Arduino sketch registers its service descriptor and handlers before
begin(), and calls update() regularly. This is communication with the
running sketch, independent of its GPIO functions: the application defines
which commands, data and results it exposes. The same bridge may use
bridge.arduino, bridge.gpio, bridge.call(...) and bridge.service(...)
while READY, without a second serial port or session. For example, host GPIO
commands can coexist with requests for a sketch's sensor reading or
configuration parameter. None of these interfaces sends unframed Serial
text, executes arbitrary sketch code, or offers unsolicited events.

Resolve a discovered name and required major version, optionally minimum
known minor version and explicit group. Do not select arbitrarily among
multiple candidates. For a newer minor use only known commands and
field semantics. A typed adapter can add contract-specific argument/result
validation; the generic interface accepts documented command IDs and
flat maps within the reviewed limits, validates the shared envelope,
inserts sid, and strips sid from successful application results after
checking it. No arbitrary unregistered group calls by default.
Read operations in custom contracts are not assumed side-effect-free
for retry purposes.

## 6. Configuration proposal

Use TOML and an explicit config path/environment variable, e.g.
PYPINBRIDGE_CONFIG, with an optional documented user-specific default
path. Precedence: explicit constructor/configure overrides, selected
configuration file, then documented defaults. If neither arguments nor
configuration specify a port, fail with an actionable error. No
configuration write on import or startup.

Illustrative explicit mapping for PinBridge examples/minimal. This
example is not a default mapping inferred from the Nano:

```toml
[connection]
port = "/dev/ttyUSB0"
baudrate = 115200
request_timeout = 0.5
startup_timeout = 5.0
discovery_timeout = 10.0
boot_delay = 2.0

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

Mapping entries identify the exact resource name, fixed-input,
fixed-output, or configurable semantics and explicit cleanup policy.
An input binding has a compatible pull policy (fixed for fixed input,
requested from MODE for configurable resources). A configurable entry
can use cleanup="release" only when RELEASE is advertised and the
application contract defines the intended effect. Cleanup may instead
be local-only if explicitly selected. Verify the expected application
name/version against the connected sketch, all requested direction
and pull combinations against the trusted mapping semantics and available
capabilities, and require one-to-one name assignments. A mapping entry
does not establish physical wiring, polarity, safety or provider state.
No profile manifest or numeric-pin fallback.

Direct resource applications need only connection settings and an
appropriate compatible service; named-method callers verify their
expected application contract independently of any GPIO map. No
automatic mapping from architecture or resource names (even "D2").

Allow explicit Windows COM ports, and Linux stable device symlinks
where available. Port listing may present OS metadata without opening
candidates; automatic active probing is not the default. Configuration
shall contain no embedded credentials. No hidden networking component.

## 7. Error model

Proposed hierarchy (exact class names to be finalized):
`PinBridgeError` with local `ConfigurationError`,
`UnsupportedOperationError`, `ConnectionError`,
`RequestTimeoutError`, `ProtocolError`, `ManagementError`,
`ServiceError` and `SessionLostError` subtypes as appropriate.
GPIO and method errors may subclass ServiceError or expose symbolic code
alongside their numeric pair; named-method application codes are interpreted
in the context of the invoked name and application contract.

Remote exceptions retain request group, command, operation, sequence,
reported error group (if any), code, resource or method name when applicable,
and typed known symbols.
Communication exceptions indicate whether no send was attempted,
a complete valid remote error was received, or a dispatched operation's
outcome is unknown. A valid management error is not a blanket guarantee
of no side effects for providers, named methods or custom services. Local validation failures are
distinguishable from transport failures and from remote rejection.
No silent fallback or default return value such as 0 for a failed read.

## 8. Verification strategy and implementation sequence

1. **Dependency and wire qualification.** Inspect actual SMP client
   transport/codec behaviour and select the implementation approach.
   Use the independent vectors in PinBridge tests/native/generate_vectors.py
   and additional independently encoded fixtures: exact packet size
   8–128, 129 rejection, CRC known value, arbitrary chunked reads,
   Base64 padding, fragment boundary adjustments, malformed lengths,
   indefinite CBOR maps, nested legitimate list/error payloads, duplicate
   keys, trailing data, integer/boolean distinctions and size limits.
2. **Transport and engine.** Define injectable fake serial/packet
   transport and monotonic clock. Test partial writes, fragmented
   responses, stale headers, timeout, disconnect, malformed payloads,
   sequence wrap (including 255→0), one in-flight request with competing
   callers, and no mutation resend after ambiguous write.
3. **Discovery and sessions.** Test echo retries, startup deadline,
   group count/index/end, duplicate or missing groups, invalid
   capacity, metadata version gating before other metadata calls,
   token failure, optional resource-only/method-only/custom-only devices,
   malformed descriptors, reset and explicit recovery. Test separate
   resource and method namespaces, exact ASCII name syntax and
   case-sensitive uniqueness; do not conflate indices with names.
   Old handles must not operate after a new generation.
4. **Native resources.** Test capability mask bits, fixed READ/WRITE
   without MODE, optional MODE and RELEASE, unregistered resources,
   normalized ADC/PWM ranges, provider errors including BUSY and FAILED,
   malformed results and partial failure. No v1 numeric pin requests,
   implicit configuration, PWM cancellation or global RESET. Verify
   discovery, session replacement and reconnect invoke no callbacks.
5. **Arduino-facing API and compatibility.** Test Arduino method names
   delegate by exact resource name to the native API without a Pi map.
   Test explicit mapping in BCM/BOARD, fixed direction/pull validation
   without MODE, explicit initial WRITE, configurable MODE, unmapped
   or duplicate targets, mismatched application identity/version,
   local-only vs RELEASE cleanup, partial success and no native GPIO.
6. **Named methods and custom services.** Test group 66 catalogue,
   discovered operation, unknown method/invalid ops/malformed arguments,
   reserved fields, void/nonempty results, error 256 and unknown codes,
   argument/result field limits and maximum encoded packet size.
   Test custom service name/version resolution and ambiguous groups,
   scalar types and reserved keys (method is permitted in custom groups),
   oversized handler responses, and shared engine lock, token and no
   mutation replay for all interfaces.
7. **Packaging and integration.** Install in a clean virtual environment,
   verify import without hardware; document configuration, API, errors,
   examples, version support, and run hardware-independent tests on
   Linux/Windows. Add fake-device integration and exchange against the
   actual controller (native mock harness where practical) to avoid
   testing only a mutually incorrect Python encoder/decoder.
8. **Nano acceptance.** Use the real minimal sketch over USB serial
   (start with harmless echo/discovery, then the registered switch/LED);
   test the named_methods sketch, a mixed-provider sketch, a known
   custom service sketch and opt-in configurable GPIO/ADC/PWM circuits,
   recording actual firmware commit, TinyCBOR build, port/baud, board and host versions.
   Exercise reset/disconnect/reconnect and loss of acknowledgements in a
   controlled setup; do not automatically invoke every registered resource.
   Confirm GPIO and service interoperation with an independent SMP client.

This order yields vertical bring-up: standard echo and discovery first,
then sessions, named resources, named methods, mapping/facade and custom
service API. Tests must accompany each implementation step. The firmware's resource
qualification (AVR build, memory and stack margins) remains a separate
PinBridge responsibility.

## 9. Decisions for review

- Confirm the public package/import name, Python 3.11 baseline and
  synchronous API.
- Qualify and select SMP/CBOR/serial dependencies before committing to
  exact libraries; confirm negotiated size behaviour with the Nano.
- Confirm TOML format, config discovery rules/default paths, and
  the proposed request/startup/discovery deadlines.
- Confirm native resource/Arduino-facing API signatures and explicit
  named-method call API, including expected application identity/version.
- Confirm supported RPi.GPIO subset (especially sequence arguments),
  fixed-function setup, explicit application-specific mapping, cleanup
  policy and facade lifecycle. No implicit default Nano mapping.
- Confirm initial hardware fixture and test scope.

The original decisions above are retained for design history. The initial
implementation and qualified dependencies are documented in the README.
