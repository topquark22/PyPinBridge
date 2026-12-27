# PyPinBridge — Protocol and Firmware Review

**Status:** Source review; interoperability and hardware tests pending.

## 1. Reviewed baseline

PinBridge main at
[3e7e8b34656d11702a87fe848c66ea891c0c32583f196f69397236a1d2d6ff83](https://github.com/topquark22/PinBridge/commit/3e7e8b34656d11702a87fe848c66ea891c0c32583f196f69397236a1d2d6ff83)
was inspected, including design/PROTOCOL.md, REQUIREMENTS.md, the platform
and service design, src/PinBridge.cpp, src/detail/{SmpHeader,SmpSerial,
SmpDispatcher,CborMap,GpioController,NanoBackend,ServiceRegistry,
ServicePayload}, public service/transport interfaces, and native test
sources. This is a source-level review, not a claim of executed tests.

The implementation is a usable development baseline for a host client.
It implements the specified management subset, metadata/session, GPIO,
and application service dispatch. It is not a complete MCUmgr server.
The current backend explicitly requires the classic ATmega328P Nano.

The firmware's metadata reports lib "0.1.0" and, for the default sketch,
app "PinBridge", appver "0.1.0". library.properties declares version
0.0.2 at this revision; the design document illustrates 1.0.0. The client
must not conflate these independent release identifiers with the wire
SMP version, profile revision or service contract version. Required
contract identity and compatible version are the compatibility gates;
display actual library and application versions, do not hardcode the
illustrative ones.

## 2. Transport and envelope

| Item | Reviewed firmware behaviour |
|---|---|
| Serial | 115200, 8N1, no flow control, default Nano HardwareSerial. Minimal sketch calls begin and repeatedly update; no startup announcement. |
| Header | 8 bytes: first byte version/op, zero flags byte, big-endian uint16 payload length and group, uint8 sequence and command. Request byte 0x08 (read) or 0x0a (write); response 0x09 or 0x0b. |
| Capacity | 128 bytes of decoded SMP packet, inclusive of 8-byte header; 120-byte CBOR maximum. Transport length and CRC are additional bytes. |
| Length prefix | Big-endian uint16 equal to decoded SMP packet size plus 2 CRC bytes; prefix itself is not counted. |
| Integrity | CRC-16/XMODEM over SMP packet only, initial 0, polynomial 0x1021, big-endian CRC suffix. Test check value for ASCII 123456789 is 0x31c3. |
| Fragment markers | Start 06 09 hex, continuation 04 14 hex; separately Base64-encoded fragments followed by LF. |
| Fragment bounds | Up to 124 Base64 characters / 93 decoded bytes per fragment; 127 wire bytes including markers and LF. |
| Assembly | Firmware bounds assembly to 1000 ms from start marker. A new start marker can discard partial assembly. |
| Dispatch | One request processed at a time; update pumps at most 64 wire bytes for TX and, when not busy, at most 64 RX bytes. No pipelining. |

The transmitter retains the two CRC bytes together with body data in the
last fragment: if a nominal 93-byte fragment would leave only 1 or 2
raw bytes, it shortens the preceding fragment to leave 3. A host may
receive different valid fragment boundaries; it must not assume one
read() returns one fragment or one fragment equals one SMP packet.
Test both standard and shorter legal fragment sizes.

Illustrative envelope: read OS echo (group 0 command 0, sequence 42) with
a one-key CBOR map `{"d":"x"}` has packet bytes
`08 00 00 05 00 00 2a 00 a1 61 64 61 78`. Its decoded packet size
is 13, so the first two decoded framing bytes are `00 0f`; append
the CRC of the 13 packet bytes before fragment encoding. This example
is not an entire raw serial frame.

Do not size payloads based on Base64 bytes, character count, transport
MTU or a presumed MCUmgr default. Until parameters are read, use small
bootstrap commands and a bounded local receive limit. Compare the exact
packet size including header with the negotiated limit before writing.
Allow expansion to a larger advertised size only within an explicit
local maximum. Report any conservative transport dependency allowance
separately; do not silently redefine buf_size.

## 3. Command support

All request maps below are CBOR diagnostic notation, not transmitted JSON.
The firmware accepts definite and indefinite top-level request maps.
PyPinBridge should send definite maps and accept both encodings on input.

### Management and discovery (no session)

| Group | Command | Operation | Request | Success |
|---:|---:|---|---|---|
| 0 | 0 | read/write | `{"d": tstr}` | `{"r": tstr}` |
| 0 | 6 | read | `{}` | `{"buf_size":128,"buf_count":1}` |
| 10 | 0 | read | `{}` | `{"count":n}` |
| 10 | 1 | read | `{}` | `{"groups":[...]}` |
| 10 | 2 | read | `{"index":i}` (or empty for 0) | `{"group":g}`, plus `"end":true` for final group |
| 65 | 0 | read | `{}` | `{"profile":"AVR_NANO","rev":1,"arch":"AVR","lib":tstr}` |
| 65 | 1 | read | `{}` | `{"app":tstr,"appver":tstr}` |
| 65 | 2 | read | `{"group":g}` | `{"name":tstr,"major":u16,"minor":u16}` |
| 65 | 3 | write | `{"sid":bstr8}` | `{"sid":bstr8}` |

Group 10 command 3 (optional details) is not implemented.
Use count plus indexed enumeration (command 2) as the bounded discovery
path; the array-returning command 1 is supported but not required.
Check group IDs are unique, count consistent and any end marker
consistent with the final index. The current order is 0, 10, optional
64, 65, then registered application groups. Do not depend on ordering.
There are at most four registered application groups in the current
firmware (at most eight groups total with GPIO); future devices may differ.
Metadata group 65 reports org.pinbridge.metadata v1.0; GPIO group 64
reports org.pinbridge.gpio v1.0 when enabled. Query group 65 metadata
for all discovered private groups needed by the host. Standard groups
have no private service metadata.

### GPIO (group 64)

All requests carry `sid`; all successful replies echo it (omitted below).

| Command | Operation | Request fields | Successful result |
|---:|---|---|---|
| 0 PIN_COUNT | read | none | count |
| 1 PIN_INFO | read | index | pin, label, caps, reserved |
| 2 MODE | write | pin, mode, optional value | acknowledgement |
| 3 READ | read | pin | value (0 or 1) |
| 4 WRITE | write | pin, value | acknowledgement |
| 5 ANALOG | read | pin | value (0–1023) |
| 6 PWM | write | pin, duty (0–255) | acknowledgement |
| 7 RELEASE | write | pin | acknowledgement |
| 8 RESET | write | none | acknowledgement |

Mode values: INPUT 0, INPUT_PULLUP 1, OUTPUT 2. Optional initial
value only for OUTPUT. PWM duty endpoints are constant outputs; READ
during active PWM produces WRONG_MODE. Digital-capable ADC pins require
input configuration; analogue-only pins do not.

Firmware capabilities: digital input 1, digital output 2, pull-up 4,
analogue input 8, hardware PWM 16; higher bits reserved. The Nano
reports 22 logical pins, D0/D1 reserved with zero caps, D2–D13 digital
with pull-up (D3/5/6/9/10/11 also PWM), A0–A5 (14–19) digital with
pull-up and ADC, A6/A7 (20/21) analogue only. The descriptor index
happens to equal the logical ID for this board; not a general contract.
Current reservation is dynamic, including sketch and transport
reservations. No command queries complete current mode/claim or output
state. A new session token does not clear existing claims or change
output levels.

### Application groups

Groups 256–65535 are registered locally with a stable contract name,
major/minor and documented command IDs/read-write operations. No schema
or command catalogue download exists in the initial protocol. Group
IDs may vary across sketches. Duplicate numeric groups are prevented;
duplicate contract names at different groups are possible. Resolve a
name/version explicitly and require group selection if ambiguous.

Application requests are flat CBOR maps, with the session field added by
the engine; the firmware hides sid from handler views. Response
builders also reserve sid, rc and err. Do not expose those keys as
user-supplied custom-service arguments.

## 4. CBOR interoperability

The actual CborMap parser permits at most 16 top-level request fields
(including sid) and keys of 1–24 printable, non-space ASCII bytes.
Values are CBOR integers, booleans and definite-length text or byte
strings. Text is valid UTF-8. No arrays, nested maps, tags, null,
floats, indefinite strings or duplicate keys in application requests.
The application reply is revalidated against the same flat-map limits.
Send explicit small definite maps and ordinary CBOR integer/boolean
types (no semantic tags or bignums). For the generic private API, use
unsigned integers up to 2^64−1 and signed integers down to −2^63
consistent with the public handler getters, further restricted by
each service's schema.

CborWriter emits **indefinite-length top-level response maps**,
including ordinary acknowledgements, successful metadata and errors.
The standard group list contains a definite array of group IDs and
grouped errors contain a definite nested map. These are intentional
exceptions to the flat-map request schema. A host decoder must accept
both definite and indefinite maps, require exactly one complete CBOR
item, reject duplicate keys before conversion to a Python dict, and
bound nesting and allocation. Do not rely on a decoder that silently
overwrites duplicate keys or ignores trailing bytes. Validate known
fields strictly; tolerate compatible, bounded additional response
fields without interpreting unknown fields as known commands.

## 5. Errors and session behaviour

Management failures are `{"rc": n}`; private service errors are
`{"err":{"group":g,"rc":n}}`. Codes are nonzero integers. Firmware
does not add sid to error maps, including NO_SESSION. Validate header
and error schema first; require sid on a successful stateful reply,
not on a group error. Reject ambiguous simultaneous rc/err or malformed
error fields. Preserve unknown numeric codes and group IDs rather than
guessing their meaning.

| Standard rc used by current dispatcher | Meaning |
|---:|---|
| 3 | Invalid argument / malformed CBOR |
| 5 | Not found |
| 7 | Message size |
| 8 | Not supported (group, command or operation) |
| 12 | SMP version too old |
| 13 | SMP version too new |

GPIO group 64: 1 BAD_PIN; 2 RESERVED_PIN; 3 UNSUPPORTED;
4 BAD_MODE; 5 BAD_VALUE; 6 NOT_CONFIGURED; 7 WRONG_MODE.
Group 65 code 1 (NO_SESSION) may be returned for any stateful group.
The error group need not equal the request group; the response header
still echoes the request group. A received NO_SESSION invalidates the
session and state cache. Other group errors may describe an application's
own effects and are not universally safe to retry.

Malformed transport/header may receive no reply. Unknown group or
invalid command route gives management NOT_SUPPORTED. An out-of-range
positive GPIO integer is saturated internally to uint16 maximum for
semantic rejection, but wrong CBOR types/negative values are invalid
arguments; host validates before encoding. The firmware may execute a
valid application handler before discovering that its reply is too large
or malformed, and a serial failure may occur after any committed
operation. Absence of a successful acknowledgement is not proof of
non-execution.

## 6. Qualification items

| Finding | Client action / open test |
|---|---|
| Packet capacity and serial framing differ in units. | Verify an independent SMP library at exact 128-byte packet boundary and fragment boundaries (89/90/91/92/93-byte packets around the 93 raw-byte limit with framing overhead). Include oversize by one, CRC split prevention and fragmented responses. |
| Server writer uses indefinite maps; strict request subset is narrower than general CBOR. | Qualify chosen codec with actual firmware maps, duplicate keys, malformed/trailing CBOR, and schema-specific exceptions. |
| Design's 1.0.0 release strings differ from firmware and packaging. | Treat these strings as diagnostics; gate on SMP and private service versions/profile. Reconcile firmware version packaging separately, not in PyPinBridge. |
| No GPIO claim/mode query, no heartbeat; session replacement preserves claims. | Design explicit recovery and cleanup; test stale token, a lost acknowledgement, reset and session replacement. |
| Optional group details, events, other management commands and profiles not implemented. | Do not request or advertise them as available. Accept application-only devices. |
| Native tests include independently generated serial vectors and mock Arduino controller tests. | Use fixtures as cross-project regression inputs; add independent Python tests and real-USB acceptance. Native controller exchange itself uses firmware framing/codec, so mock tests alone cannot establish cross-client conformance. |

The source review does not establish that a particular third-party Python
SMP client version interoperates, that an AVR build has adequate resource
margin, or that the Nano has been tested on real hardware. These remain
acceptance gates. No firmware changes are proposed in this repository.
