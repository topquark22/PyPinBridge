# PyPinBridge — Requirements

**Status:** Requirements baseline for the initial implementation; see
[README.md](../README.md) for current verification status.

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
define the project objectives. Use the current protocol and firmware for
the revised host contract; historical physical-pin mappings do not apply.
See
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
| PB-07 | Verify metadata v2 before using its commands. Discover registered GPIO resources (contract v2) and named methods (contract v1) by index; store descriptors keyed by exact names, not indices. Verify the sketch's application identity/version and explicit compatibility mapping. |
| PB-08 | Support GPIO MODE, READ, WRITE, ANALOG, PWM and RELEASE only where declared by the resource; fixed-function resources need no MODE. Providers own all hardware and state; no global GPIO RESET exists. |
| PB-09 | Expose a platform-independent native named-resource API and Arduino-style convenience methods, with a separate RPi.GPIO-compatible BCM/BOARD layer. Never infer physical pins or resource names from indices, labels or architecture. |
| PB-10 | Invoke sketch-defined named methods with documented bounded arguments and results, choosing the discovered read/write operation. Also discover custom application services by stable contract identity/version and permit explicit group selection if ambiguous. Neither requires a GPIO mapping. |
| PB-11 | Report local argument/configuration errors, standard management errors, private group errors, malformed responses, timeouts, disconnects and stale sessions distinctly. Preserve original group/code and operation context. |
| PB-12 | Invalidate knowledge of device state on communication uncertainty; require explicit recovery. Never automatically replay a potentially executed mutation. |
| PB-13 | Provide external connection/mapping configuration and a deterministic, injectable transport for tests without hardware. |
| PB-14 | Provide explicit per-resource RELEASE where supported, compatibility cleanup and connection closure as distinct operations. No implicit callback, hardware reset, global release or output restoration. Closing a connection is not evidence that outputs stopped. |
| PB-15 | Never access or fall back to the host's native GPIO, including when a serial port is missing or a pin is unsupported. |

## 3. GPIO resource semantics

The native API uses case-sensitive names registered by the sketch,
matching `[A-Za-z0-9][A-Za-z0-9_.-]{0,23}` (ASCII). A resource can be a
physical signal, debounced input, application variable or composite
control; its name has no intrinsic hardware meaning. The host discovers
only registered resources, each with a capability mask describing the
supported callbacks and MODE values. No physical address, native pin ID,
board profile, reservation flag or mode/ownership query exists.

- Digital values are 0 or 1. At the wire boundary they are CBOR integers,
  never CBOR booleans. Reject arbitrary truthy objects and out-of-range
  values.
- MODE is an optional configuration callback. INPUT, INPUT_PULLUP and
  OUTPUT (optional initial level, default low) are supported individually
  according to the resource's capability mask. Do not implicitly invoke
  MODE before READ, WRITE, ANALOG, PWM or RELEASE.
- Fixed-function resources (for example a switch and LED configured by
  the sketch) may be read or written immediately. A configurable provider
  may require explicit MODE, enforce state constraints or reject an
  operation. The host must not infer these constraints from the mask.
- READ returns the provider's digital value, potentially filtered or
  debounced independently of host polling. WRITE and PWM transitions,
  including cancellation of PWM or reading during PWM, are provider
  policy, not implicit protocol behaviour.
- ANALOG returns a normalized integer 0–1023; this is not necessarily a
  raw ADC count. PWM passes duty 0–255, not frequency, and may be
  implemented by hardware or application logic according to its contract.
- RELEASE invokes the named resource's optional cleanup callback. Its
  effect and idempotence are application-defined; it does not unregister
  the resource. GPIO command 8 (former RESET) is unsupported.
- Discovery, session establishment/replacement, reconnect and close never
  invoke resource callbacks. The sketch owns all hardware and application
  state; no host-side claim, local mode cache or session is proof of
  firmware ownership, configuration or safety.

### 3.1 Arduino-facing API

Provide an Arduino-style interface for ordinary Python applications,
including Windows, Linux (with or without a Raspberry Pi) and macOS.

| Method | Behaviour |
|---|---|
| `pinMode(name, mode, initial=None)` | Request a declared MODE callback. |
| `digitalRead(name)` | Invoke a declared READ callback. |
| `digitalWrite(name, value)` | Invoke a declared WRITE callback. |
| `analogRead(name)` | Invoke ANALOG; normalized count 0–1023. |
| `analogWrite(name, duty)` | Invoke PWM with duty 0–255, not DAC output or frequency control. |
| `release(name)`, `cleanup(names)` | Explicit RELEASE of one or a caller-selected set of resources supporting RELEASE. |

All identifiers are registered resource names, including when the sketch
chooses a name such as "D2". Integer pin numbers, implicit aliases and
enumeration indices are not accepted as identifiers. The Arduino-facing
view delegates to the same native resource API. A demonstration using
the current Minimal sketch reads "switch" and writes "led" without
pinMode. These names and their directions are specific to that sketch;
there is no automatic GPIO resource on an unmodified Arduino.

### 3.2 Communication with the running sketch

The Python connection shall expose the sketch's application identity and
version and access to explicitly registered named methods (group 66,
org.pinbridge.methods v1) independently of GPIO. Discover method names
and their single supported operation (read or write); invoke by exact
name with documented named arguments and result fields. Check the
expected application identity/version and method contract before
invocation. Discovery does not invoke a handler or describe its schema.

The generic named-method API accepts bounded flat CBOR scalar arguments
and returns result maps after verification and removal of the session
field; it handles void results and method-specific errors. Reserve sid,
method, rc and err, and enforce the 16-field and packet-size limits.
The host does not send a C++ symbol, function address or numeric method
index, infer methods from Python attributes, or assume discovery is a
schema download. Methods may wrap arbitrary application logic expressly
registered by the sketch; arbitrary remote code execution is not exposed.

Separately, the host shall support versioned custom SMP groups
(256–65535) through the existing generic service interface. Both
interfaces share the GPIO connection and session. For example the
ThresholdDemo sketch registers "setThreshold" (write) and
"getThreshold" (read); no custom group or GPIO registration is needed.

The sketch must register the operations it wants to expose before
begin() and continue calling `PinBridge::update()` in its loop.
Unframed Serial traffic must not share the PinBridge port. No separate
scripting language or unsolicited application messaging is required.

## 4. RPi.GPIO compatibility

The objective is to permit a supported existing application to change
its import statement after the user configures the controller. Proposed
usage is `import pypinbridge.GPIO as GPIO`. The initial subset is:

| API | Behaviour |
|---|---|
| `setmode(GPIO.BCM)`, `setmode(GPIO.BOARD)`, `getmode()` | Select/inspect host numbering, never send Pi numbers to firmware. Require a mode before channel operations; conflicting change requires cleanup first. |
| `setup(channel, direction, pull_up_down=..., initial=...)` | Bind a mapped channel. Configurable resource: issue the declared MODE. Fixed resource: validate the explicitly mapped fixed semantics; never issue unsupported MODE. |
| `input(channel)` | Sample one configured digital channel. |
| `output(channel, value)` | Change a configured output to LOW/HIGH. |
| `cleanup(channel=None)` | Clear selected local bindings; invoke RELEASE only when the configured cleanup policy expressly requires it and the callback is supported. Report partial failure. |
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

Provider duty-cycle and analogue operations are deliberately provided by
the native API, not pretend RPi.GPIO functions. RPi.GPIO PWM objects with
arbitrary frequency, `add_event_detect`, edge waiting, callbacks, native
Linux GPIO, and timing-dependent code are not supported initially. The
compatibility layer is a subset, not a drop-in replacement for every
RPi.GPIO feature.

## 5. Application-specific mapping

There is no default Nano mapping and no board-profile inference.
A compatibility configuration identifies the expected sketch application
name/version and explicitly maps BCM channels to registered resource
names. BOARD addresses resolve through the standard 40-pin Pi header
table to the same BCM mapping. The mapping describes the application's
contract, not the Arduino's physical wiring.

Illustrative mapping for PinBridge examples/minimal (application
"Minimal", version "1.0.0"):

| BCM | BOARD | Resource | Declared compatibility semantics | Cleanup |
|---:|---:|---|---|---|
| 17 | 11 | switch | Fixed input, pull-up | Local binding only |
| 18 | 12 | led | Fixed output | Local binding only |

These two channel assignments are a proposed example, not built-in
defaults. The real minimal sketch configures its own input pull-up and
LED output; it advertises READ for "switch" and WRITE for "led",
without MODE or RELEASE.

Validate expected application name/version, service identity/version,
unique target names, direction, supported modes/operations, cleanup
policy, and any declared fixed-function pull semantics against the
live resource catalogue and the trusted application contract. A
descriptor proves which callbacks are registered, not physical direction,
pull state or electrical wiring. Fixed-function semantics must be
explicitly provided by the application's mapping, not inferred from
READ/WRITE bits. Reject unmapped/non-GPIO Pi positions and invalid,
missing or incompatible targets; no automatic substitution.

For configurable resources, setup invokes the corresponding MODE
callback and requires the matching digital operation. For fixed resources,
setup establishes a local binding only when requested direction and pull
semantics match the mapping and discovered READ/WRITE capability; no
MODE is sent. Fixed output setup with explicit initial value may send
one WRITE; with no initial value it leaves the provider unchanged.
A conflicting setup or unsupported pull-down fails. This is validation
of the sketch's declared fixed function, not a simulated hardware
configuration. Require setup before facade input/output even when the
native resource can be used directly.

Cleanup policies must be explicit: "release" requires a declared RELEASE
callback and invokes it for a bound channel; "local-only" drops only the
local binding, without changing hardware. Local-only cleanup does not
promise a safe level or high impedance. No default cleanup write, MODE
or RESET is permitted. The Arduino-facing/native APIs are independent
of compatibility maps and use the discovered names directly.

## 6. Operational requirements

- No native Pi GPIO dependency. No serial open, reset, binding or other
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
  restoring old resource settings or invoking release callbacks.
- No implicit callback during startup, reconnect or close. The application
  decides whether to explicitly configure, release or otherwise reconcile
  resources. Explicit release failures have application-defined effects.
- A private session ID is not authentication. Local serial access is the
  trust boundary; no remote network control, security promises for CRC,
  or arbitrary memory/shell commands.
- Keep diagnostics useful without unconditionally dumping custom-service
  payloads (which may contain application data).

## 7. Initial acceptance criteria

1. A real Nano running the current minimal sketch responds to an
   independent SMP client and to PyPinBridge; echo, parameters, enumeration,
   metadata v2 and session establishment are demonstrated. Reject older
   private major versions before incompatible commands are sent.
2. The host decodes firmware responses (including indefinite maps),
   respects packet boundaries, recognizes errors and recovers from corrupt
   or fragmented serial traffic.
3. Discover the minimal sketch's two resources and read "switch", write
   "led" without MODE. Use a second provider fixture to exercise configurable
   MODE, ADC, PWM and explicit RELEASE, including errors and invalid results.
   A debounced resource should continue to be maintained by the sketch
   independently of host polling. No unregistered resource is accessible.
4. A plain Python program uses the Arduino-facing API directly by name.
   A separate RPi.GPIO-style example works in BCM and BOARD modes with
   explicit application-specific mapping, including fixed-function setup
   and local-only cleanup. No native GPIO access occurs.
5. Discover and call "setThreshold"/"getThreshold" on ThresholdDemo without
   GPIO involvement; test void and nonempty results, application errors,
   wrong operation, reserved arguments, and a mixed GPIO/method sketch.
   Test separately registered custom SMP service read/write on the same engine.
6. Prove stale sessions, lost acknowledgements, disconnects, sequence wrap
   and reset/reconnect do not cause automatic mutation replay, implicit
   callback dispatch or incorrect assumptions about resource state.
7. Automated tests run without hardware; real hardware tests are
   opt-in and document wiring, firmware and dependency revisions.

## 8. Deferred

Additional portability targets, GPIO Zero integration, event notifications,
built-in PWM generation, frequency control, I2C/SPI/RF24 drivers, multiple
controllers in the compatibility facade, watchdog/fail-safe behaviour,
wireless transports/authentication, and full MCUmgr management are
separate extensions. The transport and service abstractions must not
preclude these extensions, but they are not required for first bring-up.
