# PyPinBridge — Proposed Architecture

**Status:** Design proposal; no Python implementation yet.

See [REQUIREMENTS.md](REQUIREMENTS.md) for scope and acceptance criteria,
and [PROTOCOL_REVIEW.md](PROTOCOL_REVIEW.md) for the reviewed firmware
contract.

## 1. Design principles

A synchronous public API is appropriate for ordinary GPIO applications.
The platform-independent Arduino-facing interface is a first-class entry
point for Python applications on any supported host, not an adjunct to Pi
compatibility. Use a single connection object per controller, with a shared
transaction engine beneath the Arduino-facing interface, RPi.GPIO facade
and sketch-defined services. Keep protocol, serial I/O, board profiles,
pin numbering, and application service semantics separate.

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
 Pi-compatible app        Arduino-facing app       Custom-service app
 pypinbridge.GPIO          bridge.arduino           bridge.service(...)
         |                        |                        |
  RPi.GPIO facade          Arduino-style API        Service adapters
  BCM/BOARD mapping        logical IDs / labels            |
         |                        |                        |
         +------------------------+                        |
                    Native GPIO service                    |
                             +-----------------------------+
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
                      PinBridge on Arduino Nano
```

Proposed logical package layout (not files to be created yet):

| Module | Responsibility |
|---|---|
| pypinbridge/client.py | Public PinBridge connection; lifecycle, service discovery, session and recovery. Owns shared engine. |
| pypinbridge/_smp.py | Serialize transactions, allocate sequence numbers, validate envelopes, negotiate size, validate error envelopes. |
| pypinbridge/_cbor.py | Bounded codec adapter and CBOR validation; strict wire types, duplicate/trailing item checks. |
| pypinbridge/_transport.py | Transport interface for complete SMP packets; serial adapter/device ownership, bounded I/O, fragment assembly. |
| pypinbridge/models.py | Typed immutable DeviceInfo, ApplicationInfo, ServiceInfo, PinInfo, capabilities and connection status. |
| pypinbridge/errors.py | Stable public exception hierarchy, operation context and remote error codes. |
| pypinbridge/gpio.py | Native logical-pin GPIO service and acknowledged claim/state tracking. |
| pypinbridge/arduino.py | Arduino-facing view of the native GPIO service; familiar method names, discovered pin labels and logical IDs. No Pi numbering dependency. |
| pypinbridge/profiles.py | Known profile definitions and baseline descriptor checks; AVR_NANO revision 1 first. |
| pypinbridge/mapping.py | BCM/BOARD translation, explicit mapping validation. |
| pypinbridge/services.py | Contract resolution, typed generic service invocation, adapters. |
| pypinbridge/config.py | Configuration validation, profile/mapping loading and explicit connection settings. |
| pypinbridge/GPIO.py | RPi.GPIO-style module facade; delegates to one configured connection and tracks its own claims. |

Module names and internal splits may be simplified during implementation.
Do not require a specific Raspberry Pi library or board to import or use
pypinbridge. The Arduino-facing API and native GPIO service share the same
claim store and do not open separate connections. Avoid a second
connection opened by any service adapter.

### 2.1 Dependency qualification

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
merely because its API appears convenient. Exact versions and the final
dependency choice remain open until the interoperability test. No
third-party implementation has been qualified in this design review.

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
multi-pin compatibility calls acquire an appropriate connection-level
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
| DISCOVERING | Reading parameters, device/application metadata and service contracts, establishing session and optional pin discovery. |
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
   sufficient for the profile's bootstrap commands, and clamp capacity
   to the local configured bound. buf_count does not enable pipelining.
4. Enumerate group count and IDs by index; require groups 0, 10 and 65.
   Read device and app info. Validate metadata contract name/version and
   required service identities/versions. GPIO group 64 is optional for
   application-only clients. Validate any explicitly configured expected
   application name/version. Library version is diagnostic.
5. Establish `secrets.token_bytes(8)` with group 65 command 3/write and
   verify the exact token. Do not reuse a prior session. If establishment
   fails, do not send private stateful commands; start a fresh explicit
   synchronization rather than blindly replaying the write.
6. If GPIO is requested and available, validate its contract v1, read
   pin count and every descriptor by index. Validate uniqueness, range,
   types, capability combinations and expected profile/revision where
   applicable. Verify the mapping before enabling the compatibility
   facade. Unavailable or incompatible GPIO must not prevent a purely
   application-service connection unless GPIO was explicitly required.
7. Transition READY. Publish a coherent discovery snapshot. Do not
   issue MODE, RELEASE or RESET automatically.

The proposed ordinary request deadline is 500 ms and startup budget
5 s, both configurable. Bootloader delay and all bootstrap retries
consume the startup budget; discovery may use a separately configurable
total budget (proposed 10 s) because it involves many sequential
requests. Use per-request limits within the applicable total budget.
Set explicit host bounds for maximum packet size, group count and
pin count; the Nano uses 128 bytes, up to 8 groups, 22 descriptors.
Proposed generic local bounds are 4096 packet bytes, 256 group
descriptors and 512 pin descriptors, configurable subject to protocol
ranges. Do not blindly allocate according to device-supplied counts.

Native USB reenumeration may alter the port name. An explicit reconnect
can accept a new port, or resolve a configured stable OS device
identifier uniquely. Never silently switch to an arbitrary similarly
named device.

### 4.2 Cache and ownership semantics

Distinguish immutable discovery snapshots (for the current connection
generation) from mutable reservation observations and acknowledged local
pin claims (unconfigured/INPUT/INPUT_PULLUP/OUTPUT/PWM active).
Do not infer actual hardware modes from descriptors or read values
from a cached last write. A pin not claimed by this client is of
unknown remote ownership, not necessarily electrically unconfigured.
A successful MODE creates/updates an acknowledged claim, WRITE and PWM
update its mode knowledge, RELEASE removes it; RESET clears all client
claim knowledge. Do not enforce GPIO ownership by pretending the session
token protects against others on the physical serial link.

On a known GPIO error, preserve acknowledged state if the operation is
documented not to mutate; on RESERVED_PIN, NOT_CONFIGURED or WRONG_MODE,
invalidate the affected cached claim/reservation observation as
appropriate and require explicit refresh/reconfiguration. Local sketch
changes may make even previously successful configuration stale.

Invalidate all session-scoped service handles, cached claims and
discovery validity on disconnection, timeout, suspected reset, invalid
matching reply or NO_SESSION. Retain prior values only as diagnostic
history, clearly stale. Give each successful connect a new generation;
old handles must reject rather than target a potentially different
controller/service group. On explicit recovery, repeat the full
handshake and discovery. Do not restore or reset GPIO automatically.
A previously configured output may still be driven after a timeout or
port closure. A successful fresh session without a hardware reset does
not release old pins; callers must deliberately reconcile hardware.

### 4.3 Cleanup and connection closure

The native GPIO client tracks claims acknowledged through that client.
RELEASE is per pin and succeeds for an already unclaimed, available
digital pin. Compatibility cleanup releases only its own acknowledged
claims, using RELEASE for each. Do not treat a GPIO RESET as a synonym
for cleanup: RESET releases every firmware-controlled GPIO claim,
including those left by a previous host session. Provide it as an
explicit native operation.

Keep one GPIO state store per connection. The compatibility facade is a
logical owner of a subset of acknowledged claims; prohibit or explicitly
coordinate overlapping native/compatibility operations on the same
physical pin so cleanup cannot release another layer's claim. Clear
claim entries on each successful release; on failure, raise with
which releases were acknowledged and what remains unknown. Multi-pin
operations are sequential rather than atomic.

Closing the serial port is separate from cleanup, and context-manager
exit closes only. Do not send a hidden RESET or suppress a cleanup
failure. A caller needing release-on-shutdown explicitly calls cleanup
while ready, before close. After a communication fault, close can
succeed without any guarantee about the controller's outputs.

## 5. Proposed public API

Signatures and examples below are design sketches, not executable
library code yet. The Arduino-facing interface is independent of the
RPi.GPIO facade and its configuration; a Python program may also call
sketch-defined services through the same PinBridge connection.

### 5.1 Connection and native GPIO

```python
from pypinbridge import PinBridge, Mode

with PinBridge(port="/dev/ttyUSB0") as bridge:
    print(bridge.device_info, bridge.application_info)
    gpio = bridge.gpio
    print(gpio.pins())                  # descriptors by logical ID
    gpio.setup(2, Mode.OUTPUT, initial=0)
    gpio.write(2, 1)
    gpio.setup(14, Mode.INPUT)
    sample = gpio.analog_read(14)       # A0; raw 0..1023
    sample_aux = gpio.analog_read(21)   # A7, no MODE required
    gpio.setup(3, Mode.OUTPUT)
    gpio.pwm(3, 127)                    # 8-bit hardware duty
    gpio.cleanup()                      # deliberately release own claims
```

Proposed PinBridge constructor stores configuration only;
`connect()` opens/handshakes and `__enter__` calls it.
`close()`, `reconnect()`, `device_info`, `application_info`,
`services()`, `service(...)`, `gpio`, `arduino` and connection state are
public. Native gpio has `pins(refresh=False)`, `setup(pin, mode,
initial=None)`, `read(pin)`, `write(pin, value)`,
`analog_read(pin)`, `pwm(pin, duty)`, `release(pin)`,
`cleanup()` and explicit `reset()`. The output initial value is
omitted only when not supplied. Native service methods use the
wire logical ID, not BCM, BOARD or arbitrary string labels.
Use typed descriptors for discovery; labels are descriptive rather
than alternate identifiers for a physical pin.

For explicit application-only connection, allow GPIO discovery to be
disabled and lazily require it when accessing bridge.gpio or bridge.arduino.

### 5.2 Arduino-facing API

A normal Python program can control an Arduino directly, without BCM or
BOARD numbering or a Raspberry Pi GPIO configuration. For example, on
Windows with a Nano attached to COM3:

```python
from pypinbridge import PinBridge, Mode

with PinBridge(port="COM3") as bridge:
    arduino = bridge.arduino
    arduino.pinMode("D2", Mode.OUTPUT, initial=0)
    arduino.digitalWrite("D2", 1)
    arduino.pinMode("A0", Mode.INPUT)
    value = arduino.analogRead("A0")
    arduino.pinMode(3, Mode.OUTPUT)
    arduino.analogWrite(3, 127)
    arduino.cleanup()
```

The same API works with an appropriate port name on Linux/macOS.
The proposed `bridge.arduino` property provides an Arduino-facing view
of `bridge.gpio`, with `pinMode`, `digitalRead`, `digitalWrite`,
`analogRead`, `analogWrite`, `release`, `cleanup` and `reset`.
Expose the same Mode enum (INPUT, INPUT_PULLUP, OUTPUT); digital levels
are integer 0/1. Translate Arduino-style calls to native logical GPIO
operations rather than implementing a second state machine. Numeric pins
are logical IDs; exact, unique live descriptor labels also resolve to
those IDs. Both forms share a claim record. Do not assume the native
Arduino core constant is a universally valid logical ID. No Pi mapping
or preconfigured Pi-compatible profile is needed for direct access using verified GPIO
service semantics and discovered capabilities.

As with the native API, pinMode is explicit; an ADC-only input needs no
pinMode, and analogWrite means hardware PWM duty 0–255, not arbitrary
frequency, software PWM or true analogue DAC output. The Arduino-facing
view and native GPIO API have the same ownership/cleanup scope.

### 5.3 Compatibility facade

After external configuration, ordinary supported applications use:

```python
import pypinbridge.GPIO as GPIO

GPIO.setmode(GPIO.BCM)
GPIO.setup(17, GPIO.OUT, initial=GPIO.LOW)
GPIO.output(17, GPIO.HIGH)
GPIO.cleanup()
```

The module is a singleton facade for one default configured connection.
Import is side-effect free. Either `GPIO.configure(...)` binds an
explicitly configured client (before any pin operations), or a lazy
connection is established at the first operation needing hardware
using external configuration. `setmode` alone need not open serial.
The connection is shared across facade operations; it must not guess
a port when no configuration is available. Provide explicit
`GPIO.close()` for transport shutdown and `GPIO.getmode()`.
Cleaning all facade claims successfully clears numbering mode; per-pin
cleanup need not clear it. An uncertainty/failure is reported rather
than pretending all channels were released. Unsupported compatibility
features fail explicitly and never import native RPi.GPIO.
Constants are facade-level symbols; translate to protocol enums
instead of sending their numeric values directly.

### 5.4 Generic application service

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
bridge.arduino or bridge.gpio and bridge.service(...) in any order while
READY, without a second serial port or session. For example, host GPIO
commands can coexist with requests for a sketch's sensor reading or
configuration parameter. Neither interface sends unframed Serial text,
executes arbitrary sketch code, or offers unsolicited events in v1.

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
configuration write on import or startup. Example (illustrative):

```toml
[connection]
port = "/dev/ttyUSB0"
baudrate = 115200
request_timeout = 0.5
startup_timeout = 5.0
discovery_timeout = 10.0
boot_delay = 2.0

[device]
profile = "AVR_NANO"
revision = 1
# app = "PinBridge"       # optional expected application name

[gpio]
mapping = "nano-default"
```

A custom mapping replaces rather than silently merges with the default:

```toml
[gpio]
mapping = "custom"

[gpio.bcm_to_logical]
"17" = 2
"18" = 6
"23" = 14
```

Custom maps must name a profile/revision and be checked against an
installed or explicitly supplied trusted profile definition and live
descriptors. Verify expected labels and required capability bits
(in particular correct digital support); for a known profile compare
baseline known capabilities and permanent reservations. A dynamic
reservation makes that target unavailable while reserved, not a
reason to remap it. Unknown capability bits are ignored, not assigned
new meanings. For a new profile, require explicit expected descriptors
and mapping definition before compatibility use; the exact file format
for additional profile manifests is deferred. Use meaningful errors for
duplicate IDs, incompatible profile, absent targets, unsupported
capabilities and invalid channels.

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
GPIO errors may subclass ServiceError or expose symbolic code alongside
its numeric pair.

Remote exceptions retain request group, command, operation, sequence,
reported error group (if any) and code, with typed known symbols.
Communication exceptions indicate whether no send was attempted,
a complete valid remote error was received, or a dispatched operation's
outcome is unknown. A valid management error is not a blanket guarantee
of no side effects for custom services. Local validation failures are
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
   capacity, metadata/version mismatch, token failure, service-only
   device, malformed descriptors, reset and explicit recovery.
   Test that old service handles never operate after a new generation.
4. **Native GPIO.** Test mode/value/claim tracking, all capabilities,
   reserved/unknown pins, logical IDs differing from enumeration index,
   ADC-only pins, PWM endpoints and cancellation, ordinary grouped
   errors, partial failures and distinction between RELEASE and RESET.
5. **Arduino-facing API, profile and compatibility.** Test that Arduino
   method names and exact descriptor labels delegate to the same native
   logical IDs and claim store without a Pi map. Test the complete default
   map in BCM/BOARD modes, custom maps, aliases, invalid physical pins,
   dynamically reserved pins, mismatched profiles, facade cleanup and
   connection sharing, unsupported operations and multi-channel
   partial success. Prove no native GPIO access even when serial fails.
6. **Custom services.** Test name/version resolution, ambiguous groups,
   generic flat scalar types, reserved keys, grouped errors from a
   different group, oversized/malformed handler responses, and shared
   GPIO/service engine lock and token. Demonstrate a sketch-defined service
   alongside direct Arduino-facing GPIO operations on one connection.
7. **Packaging and integration.** Install in a clean virtual environment,
   verify import without hardware; document configuration, API, errors,
   examples, version support, and run hardware-independent tests on
   Linux/Windows. Add fake-device integration and exchange against the
   actual controller (native mock harness where practical) to avoid
   testing only a mutually incorrect Python encoder/decoder.
8. **Nano acceptance.** Use the real minimal sketch over USB serial
   (start with harmless echo/discovery); separately test a known custom
   service sketch and opt-in GPIO circuits, recording actual firmware
   commit, TinyCBOR build, port/baud, board and host versions.
   Exercise reset/disconnect/reconnect and loss of acknowledgements in a
   controlled setup; do not automatically drive every discovered pin.
   Confirm GPIO and service interoperation with an independent SMP client.

This order yields vertical bring-up: standard echo and discovery first,
then sessions, native GPIO, mapping/facade and custom service API. Tests
must accompany each implementation step. The firmware's resource
qualification (AVR build, memory and stack margins) remains a separate
PinBridge responsibility.

## 9. Decisions for review

- Confirm the public package/import name, Python 3.11 baseline and
  synchronous API.
- Qualify and select SMP/CBOR/serial dependencies before committing to
  exact libraries; confirm negotiated size behaviour with the Nano.
- Confirm TOML format, config discovery rules/default paths, and
  the proposed request/startup/discovery deadlines.
- Confirm native logical and Arduino-facing API signatures, supported RPi.GPIO subset
  (especially sequence arguments), default mapping and facade lifecycle.
- Confirm initial hardware test scope and whether to support explicitly
  supplied profile definitions in the first release or defer that
  mechanism while rejecting unknown mappings.

No source code, dependency pins, build artefacts or tests are introduced
at this stage.
