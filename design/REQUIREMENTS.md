# PyPinBridge — Requirements

**Status:** Proposed, for review before implementation.

## 1. Purpose and scope

PyPinBridge is the Python companion to PinBridge, initially for a Raspberry
Pi 5 and a classic ATmega328P Arduino Nano. A host uses the controller
over its USB serial connection instead of the Pi's physical GPIO header.
The core client shall also be usable on other Linux hosts, Windows and
macOS, independently of Raspberry Pi hardware. Initial hardware acceptance
is on the classic Nano; other platforms require separate verification.

PinBridge is a discoverable service controller, not just a GPIO expander.
The client shall support both GPIO and application-defined services
through a common connection and session. An Arduino-facing API shall be
usable from ordinary Python programs on any supported host platform,
without Pi hardware, BCM/BOARD numbering, or a Pi GPIO mapping.
Applications using only custom services need not configure or use GPIO.

The normative wire contract is PinBridge's
[protocol profile](https://github.com/topquark22/PinBridge/blob/main/design/PROTOCOL.md),
including the cited standard SMP and CBOR specifications. The
[PinBridge requirements](https://github.com/topquark22/PinBridge/blob/main/design/REQUIREMENTS.md)
define the initial host compatibility and proposed mapping. See
[PROTOCOL_REVIEW.md](PROTOCOL_REVIEW.md) for the reviewed firmware revision,
actual wire behaviour and outstanding interoperability questions.

## 2. Functional requirements

| ID | Requirement |
|---|---|
| PB-01 | Communicate using SMP v2 (encoded version 1), standard SMP console/serial framing, CRC16 and CBOR; no ASCII bridge protocol. |
| PB-02 | Use configurable USB serial port, startup and request deadlines, with 115200 baud, 8N1 and no flow control by default. |
| PB-03 | Synchronize using a fresh random 16-hex-digit echo string; negotiate message capacity and enumerate registered groups; discover device, application and service contract metadata. |
| PB-04 | Establish a fresh random eight-byte session token; include it on all private stateful commands and verify the echoed token in successful replies. |
| PB-05 | Permit only one outstanding SMP transaction per device, across management, GPIO and custom services. Verify response version, operation, group, command, sequence, payload size and applicable session. |
| PB-06 | Enforce negotiated packet limits, validate CBOR and command-specific schemas, distinguish booleans from integers, and reject malformed or ambiguous data. |
| PB-07 | Discover GPIO pins by index and store descriptors by logical ID. Verify the selected profile/revision and the configured mapping before enabling GPIO. |
| PB-08 | Support GPIO MODE, READ, WRITE, ANALOG, PWM, RELEASE and RESET, respecting current firmware capabilities, reservations and explicit mode requirements. |
| PB-09 | Expose a platform-independent Arduino-facing GPIO API over the native logical-pin API, with a separate RPi.GPIO-compatible BCM/BOARD layer. Do not invent aliases or infer pin IDs from descriptor indices. |
| PB-10 | Communicate with the running Arduino sketch through explicitly registered application services. Discover services by stable contract name and compatible major/minor version; permit explicit selection by group if names are ambiguous. Call documented read/write commands without a GPIO mapping. |
| PB-11 | Report local argument/configuration errors, standard management errors, private group errors, malformed responses, timeouts, disconnects and stale sessions distinctly. Preserve original group/code and operation context. |
| PB-12 | Invalidate knowledge of device state on communication uncertainty; require explicit recovery. Never automatically replay a potentially executed mutation. |
| PB-13 | Provide external connection/mapping configuration and a deterministic, injectable transport for tests without hardware. |
| PB-14 | Provide explicit GPIO cleanup, connection closure and logical GPIO reset as distinct operations. Closing a connection is not evidence that outputs stopped. |
| PB-15 | Never access or fall back to the host's native GPIO, including when a serial port is missing or a pin is unsupported. |

## 3. GPIO semantics

The logical API uses discovered unsigned 16-bit logical pin IDs. Provide
descriptor queries, input, input with pull-up, output with an optional
initial level (default low), digital read/write, raw 10-bit analogue
read, hardware PWM duty (0–255), release and logical reset.

- Digital values are 0 or 1. At the wire boundary they are CBOR integers,
  never CBOR booleans. Reject arbitrary truthy objects and out-of-range
  values.
- MODE claims a digital pin; READ, WRITE, PWM and digital-capable ADC
  access require the appropriate explicit configuration. Do not
  silently configure pins as a side effect of reading or writing.
- A6/A7 on the Nano are analogue-only and may be sampled directly.
- Digital reads are live samples. A read on active PWM is an error;
  WRITE cancels PWM; PWM endpoints 0 and 255 are constant levels.
  PWM frequency is determined by the controller, not the host.
- RELEASE relinquishes one claim; RESET releases all controller GPIO
  claims, not the device, session or application services.
- Firmware is authoritative. Client-side checks improve diagnostics but
  are not a substitute for server validation. Dynamic reservations can
  change; descriptor refresh is not a readback of mode or output state.
- No voltage conversion, electrical equivalence, isolation or real-time
  behaviour is implied by the common API.

### 3.1 Arduino-facing API

Provide an Arduino-style interface for ordinary Python applications, including
Windows, Linux (with or without a Raspberry Pi) and macOS. The proposed
methods are familiar from Arduino:

| Method | Behaviour |
|---|---|
| `pinMode(pin, mode, initial=None)` | Configure INPUT, INPUT_PULLUP or OUTPUT; optional initial level for OUTPUT. |
| `digitalRead(pin)` | Sample an explicitly configured digital pin. |
| `digitalWrite(pin, value)` | Set an explicitly configured digital output to 0 or 1. |
| `analogRead(pin)` | Sample ADC, returning a raw 10-bit count. |
| `analogWrite(pin, duty)` | Set hardware PWM duty (0–255) on a capable configured output, not DAC output or software PWM. |
| `release(pin)`, `cleanup()`, `reset()` | Explicit per-pin release, cleanup of acknowledged claims, or global logical GPIO reset. |

The Arduino-facing interface accepts discovered logical IDs and exact,
unambiguous discovered labels (such as D2 and A0 on the Nano). A numeric
identifier denotes the board profile's logical pin, not a guaranteed
native Arduino core constant. Labels and IDs resolve to one claim record;
unknown or ambiguous labels are errors. The native logical-pin API and
Arduino-facing methods share state and semantics. No Pi map is required.
Arduino method names are a convenience, not an emulation of every Arduino
core function; the PinBridge capabilities and mode restrictions apply.

### 3.2 Communication with the running sketch

The Python connection shall expose the sketch's application information
and allow access to its registered custom services independently of GPIO.
A sketch may expose sensor readings, parameters, computed values or
application commands via its documented SMP read/write handlers. The
host supplies the service contract and arguments and receives the result
or structured error through the same USB connection as GPIO.

This does not require a separate Arduino-side scripting language, serial
text protocol or generic remote execution. The sketch must explicitly
register the services it wants to expose and continue calling
`PinBridge::update()` in its loop. An arbitrary unmodified Arduino sketch
cannot be controlled this way, and arbitrary unframed Serial traffic must
not share the PinBridge port. Application messaging beyond the registered
request/response service model is not an initial requirement.

## 4. RPi.GPIO compatibility

The objective is to permit a supported existing application to change
its import statement after the user configures the controller. Proposed
usage is `import pypinbridge.GPIO as GPIO`. The initial subset is:

| API | Behaviour |
|---|---|
| `setmode(GPIO.BCM)`, `setmode(GPIO.BOARD)`, `getmode()` | Select/inspect host numbering, never send Pi numbers to firmware. Require a mode before channel operations; conflicting change requires cleanup first. |
| `setup(channel, direction, pull_up_down=..., initial=...)` | IN with PUD_OFF/PUD_UP, OUT with an optional initial 0/1; explicit setup before use. |
| `input(channel)` | Sample one configured digital channel. |
| `output(channel, value)` | Change a configured output to LOW/HIGH. |
| `cleanup(channel=None)` | Release one or all pins claimed through this compatibility instance; no global RESET implicitly. |
| `BCM, BOARD, IN, OUT, HIGH, LOW, PUD_OFF, PUD_UP` | Supported symbolic constants, mapped explicitly to wire values. |
| `PUD_DOWN` | Recognizable unsupported request; reject explicitly. |

Support scalar channels first. The proposed compatibility milestone also
supports lists/tuples for setup, output and cleanup, with explicit
broadcast or corresponding-value rules as appropriate. Validate all
local arguments before sending anything; execute sequentially and
document partial success on a remote failure. No atomic batch guarantee.
An empty or unmapped channel, a Pi power/ground pin, inconsistent
arguments, unsupported pull-down or unavailable capability must not
silently become another pin or operation.

Hardware duty-cycle and ADC operations are deliberately provided by the
native API, not pretend RPi.GPIO functions. RPi.GPIO PWM objects with
arbitrary frequency, `add_event_detect`, edge waiting, callbacks, native
Linux GPIO, and timing-dependent code are not supported initially. The
compatibility layer is a subset, not a drop-in replacement for every
RPi.GPIO feature.

## 5. Profile and mapping

The proposed default from PinBridge REQUIREMENTS.md applies only to
AVR_NANO revision 1 (classic ATmega328P Nano):

| BCM | BOARD | Nano label | Logical ID |
|---:|---:|---|---:|
| 2 | 3 | A4 | 18 |
| 3 | 5 | A5 | 19 |
| 4 | 7 | D4 | 4 |
| 5 | 29 | A3 | 17 |
| 8 | 24 | D10 | 10 |
| 9 | 21 | D12 | 12 |
| 10 | 19 | D11 | 11 |
| 11 | 23 | D13 | 13 |
| 12 | 32 | D3 | 3 |
| 13 | 33 | D5 | 5 |
| 17 | 11 | D2 | 2 |
| 18 | 12 | D6 | 6 |
| 19 | 35 | D9 | 9 |
| 22 | 15 | D8 | 8 |
| 23 | 16 | A0 | 14 |
| 24 | 18 | A1 | 15 |
| 25 | 22 | A2 | 16 |
| 27 | 13 | D7 | 7 |

D0/D1 are reserved; A6/A7 (20/21) are analogue-only. Other BCM values
are unmapped. This table describes signal correspondence, not equivalent
timing, voltage, PWM frequency, or actual bus support.

Use one canonical BCM-to-logical map with BOARD resolved through the
standard 40-pin Pi header mapping. Reject duplicate physical target
assignments, unsupported mappings, invalid BCM/BOARD numbers and
mismatched descriptors. User mappings can omit pins or supply a different
one-to-one assignment. Unknown profiles/revisions shall not use the Nano
mapping; require an explicit verified profile definition and mapping
before Pi GPIO compatibility is enabled. Native logical GPIO can use
verified service semantics and live descriptors without Pi numbering.

Dynamic reservations are not a different board revision. A mapped pin
that is currently reserved is unavailable, but need not disable all
other valid mapped pins. Never assume a descriptor's label alone proves
the physical wiring of a nonstandard or integrated-peripheral board.

## 6. Operational requirements

- No native Pi GPIO dependency. No serial open, reset, claim or other
  device side effect on module import.
- Explicit port selection; no default guess among arbitrary connected
  serial devices. Do not open every candidate port to probe identity.
- No competing independent transport for the GPIO and application APIs.
  Concurrent callers must serialize or fail clearly, without overlapping
  requests. No hidden background mutations.
- Opening a Nano port can trigger reset. Allow bootloader delay and
  bounded synchronization attempts; tolerate startup noise.
- Failed or missing acknowledgement of a sent mutation means its outcome
  may be unknown. Invalidate affected knowledge and stop issuing ordinary
  commands when the session/stream is suspect. Explicit reconnection
  repeats discovery and session establishment, without automatically
  restoring old GPIO settings or releasing old claims.
- No implicit RESET during startup, reconnect or close. The application
  decides whether to explicitly reset GPIO, reconfigure intended pins,
  or leave controller state unchanged. Cleanup uses acknowledged RELEASE.
- A private session ID is not authentication. Local serial access is the
  trust boundary; no remote network control, security promises for CRC,
  or arbitrary memory/shell commands.
- Keep diagnostics useful without unconditionally dumping custom-service
  payloads (which may contain application data).

## 7. Initial acceptance criteria

1. A real Nano running the current minimal sketch responds to an
   independent SMP client and to PyPinBridge; successful echo, parameters,
   group discovery, metadata and session establishment are demonstrated.
2. The host decodes firmware responses (including indefinite maps),
   respects packet boundaries, recognizes errors and recovers from corrupt
   or fragmented serial traffic.
3. On a real board, discover the 22 descriptors, verify reservations and
   mapping, configure output/input, exercise pull-up, ADC and hardware PWM
   on appropriate test circuits, release and explicitly reset GPIO.
4. A plain Python program uses the Arduino-facing API directly by logical
   pin ID or discovered label, without configuring any Pi mapping. A
   separate RPi.GPIO-style example works over USB using BCM and BOARD
   addressing; no native GPIO access occurs on success or failure.
5. A documented sketch-defined read/write service works alongside GPIO on
   the same connection, and with an application-only firmware configuration
   without GPIO involvement.
6. Tests prove stale sessions, lost acknowledgements, disconnects,
   sequence wrap and reset/reconnect do not cause automatic mutation
   replay, incorrect ownership claims or implicit output restoration.
7. Automated tests run without hardware; real hardware tests are
   opt-in and document wiring, firmware and dependency revisions.

## 8. Deferred

Other controller profiles, GPIO Zero integration, event notifications,
software PWM, frequency control, I2C/SPI/RF24 drivers, multiple
controllers in the compatibility facade, watchdog/fail-safe behaviour,
wireless transports/authentication, and full MCUmgr management are
separate extensions. The transport and service abstractions must not
preclude these extensions, but they are not required for first bring-up.
