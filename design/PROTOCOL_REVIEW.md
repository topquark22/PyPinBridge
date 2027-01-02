# PyPinBridge — Protocol and Firmware Review

**Status:** Historical source review. Subsequent independent interoperability
qualification is recorded in [tests/smpclient/README.md](../tests/smpclient/README.md).
For subsequent release and development results, see the shared
[validation record](https://github.com/topquark22/PinBridge/blob/main/docs/VALIDATION.md).

## 1. Reviewed baseline

PinBridge main at
[8d1e2c680c57899ef342d42b6affbdf1d41e06113a60d58db8e1d2949c5ef615](https://github.com/topquark22/PinBridge/commit/8d1e2c680c57899ef342d42b6affbdf1d41e06113a60d58db8e1d2949c5ef615)
was inspected, including the revised design/PROTOCOL.md,
ARDUINO_API.md and EXTENSIONS.md, src/PinBridge.cpp, public resource,
method and service descriptors, src/detail/{NamedRegistry,SmpDispatcher,
CborMap,ServicePayload,SmpHeader,SmpSerial}, library.properties,
the minimal and named_methods examples and native test sources.

The implemented private GPIO and metadata contracts are now v2.0, an
incompatible break from v1.0; named methods are the new optional v1.0
contract. The SMP envelope and serial transport remain unchanged.

PinBridge no longer implements a physical GPIO backend, enumerates
hardware pins or tracks their modes and ownership. The sketch registers
named resources with callbacks, and separately registers named methods
with declared read/write operations. The firmware merely validates and
dispatches. No reserved pins, implicit GPIO claims or global reset exist
in this contract. GPIO and methods may both be absent. Some host-side
sections of the upstream REQUIREMENTS.md still describe the old profile
and pin mapping: use the revised PROTOCOL.md and implementation as
authoritative for wire behaviour.

The library reports 0.2.0, also declared by library.properties; default
application metadata is "PinBridge", version "0.2.0". The minimal
example instead declares "Minimal", "1.0.0", and named_methods declares
"ThresholdDemo", "1.0.0". Library release, application identity/version,
private service versions and SMP version remain independent. Metadata
contains architecture and library version, not a board/profile identity.

This is a source review, not a claim of independently executed tests.
The upstream documentation reports native test success; classic Nano
build, footprint and on-device cross-client qualification remain pending
at the reviewed revision. No change is made to PinBridge.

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
| 65 | 0 | read | `{}` | `{"arch":"AVR","lib":"0.2.0"}` |
| 65 | 1 | read | `{}` | `{"app":tstr,"appver":tstr}` |
| 65 | 2 | read | `{"group":g}` | `{"name":tstr,"major":u16,"minor":u16}` |
| 65 | 3 | write | `{"sid":bstr8}` | `{"sid":bstr8}` |

Group 10 command 3 (optional details) is not implemented.
Use count plus indexed enumeration (command 2) as the bounded discovery
path; the array-returning command 1 is supported but not required.
Check group IDs are unique, count consistent and any end marker
consistent with the final index. The current order is 0, 10, optional
64, 65, optional 66, then registered custom groups. Do not depend on
ordering. Default registry limits are eight GPIO resources, four
methods and four custom groups (at most nine groups in total);
resource/method capacities can be overridden at build time (1–255).
These are implementation limits, not host assumptions.

After discovering groups, query group 65 command 2 with group=65
**before** device information or session establishment. Its
identity org.pinbridge.metadata and major=2 must match. The command
2 metadata payload is unchanged from v1, enabling a clean rejection
of old contracts. Verify org.pinbridge.gpio major=2 if group 64
is needed and org.pinbridge.methods major=1 if group 66 is needed.
Minor versions may be accepted for known compatible semantics.
Standard groups have no private service metadata.

### GPIO resources (group 64, contract v2.0)

All requests carry `sid`; all successful replies echo it (omitted below).

| Command | Operation | Request fields | Successful result |
|---:|---|---|---|
| 0 RESOURCE_COUNT | read | none | count |
| 1 RESOURCE_INFO | read | index | name, caps |
| 2 MODE | write | name, mode, optional value | acknowledgement |
| 3 READ | read | name | value (0 or 1) |
| 4 WRITE | write | name, value | acknowledgement |
| 5 ANALOG | read | name | value (0–1023) |
| 6 PWM | write | name, duty (0–255) | acknowledgement |
| 7 RELEASE | write | name | acknowledgement |
| 8 | unsupported (reserved) | — | — |

Names are case-sensitive, ASCII 1–24 bytes, matching
`[A-Za-z0-9][A-Za-z0-9_.-]{0,23}`; descriptor index is only for
enumeration. No physical pin number, label or reserved flag is returned.
The old "pin" key is invalid. The registry is immutable while active.

| Capability bit value | Callback or mode |
|---:|---|
| 1 | READ |
| 2 | WRITE |
| 4 | ANALOG |
| 8 | PWM |
| 16 | MODE INPUT |
| 32 | MODE INPUT_PULLUP |
| 64 | MODE OUTPUT |
| 128 | RELEASE |

Other bits are reserved. A valid registration has at least one capability.
Do not apply v1 digital/ADC or PWM capability dependencies: modes and
callbacks may be declared independently. Mode enum: INPUT 0, INPUT_PULLUP
1, OUTPUT 2; optional initial value only for OUTPUT, defaults to 0.
Capabilities describe permission to invoke a callback, not actual
hardware or provider mode. The firmware validates the fields and
capability before callback invocation, returns valid normalized ranges
or FAILED for invalid provider status/analogue result. Read/write
on fixed resources needs no MODE. Provider defines all transitions,
PWM implementation, release semantics and state constraints.

Example: Minimal registers "switch" mask 1 and "led" mask 2. Neither
supports MODE or RELEASE; no other resources are implicitly present.
Group 64 is omitted with no registered resources. No RESET or automatic
cleanup callback exists; callback dispatch occurs only for valid
explicit operations. Session replacement invokes no resource callbacks.

### Named methods (group 66, org.pinbridge.methods v1.0)

All requests and successful replies include sid.

| Command | Operation | Additional request fields | Additional success fields |
|---:|---|---|---|
| 0 METHOD_COUNT | read | none | count |
| 1 METHOD_INFO | read | index | name, ops |
| 2 CALL | read or write as declared | method, argument fields | result fields |

Method names use the same syntax but a separate namespace. ops is
exactly 1 (read) or 2 (write), not both. The registry rejects duplicates
and declares a single operation per method; discover before selecting
CALL operation. CALL identifies by method name, never index. The
firmware blocks missing or malformed names, unknown methods, disallowed
operations, invalid sessions and oversized/malformed request maps
before executing the handler. Discovery does not invoke application
code. Only the handler knows the method's argument schema and state
semantics. The handler sees neither sid nor method; the protocol
reserves sid, method, rc and err in the argument and result maps.
16 total fields permit up to 14 arguments (sid and method consume two)
or 15 result fields. A void success is just sid.

The named_methods sketch registers setThreshold (ops 2, value integer
0–1023, void result; application error 256 for invalid value) and
getThreshold (ops 1, no arguments, result value). Its group list has
0, 10, 65, 66 and no GPIO. No custom group is necessary. The host
must validate the sketch's expected application identity/version as
well as the method name/operation.

### Application groups

Groups 256–65535 are registered locally with a stable contract name,
major/minor and documented command IDs/read-write operations. No schema
or command catalogue download exists in the initial protocol. Group
IDs may vary across sketches. Duplicate numeric groups are prevented;
duplicate contract names at different groups are possible. Resolve a
name/version explicitly and require group selection if ambiguous.

Application requests are flat CBOR maps with sid added by the engine;
the firmware hides sid from handler views. Reserve sid, rc and err for
custom groups. Unlike group 66, "method" is not a reserved custom-group
key. Successful results echo sid; verify and remove it before returning
application fields. Generic named methods and custom groups can coexist
and use the same shared transaction engine.

## 4. CBOR interoperability

The actual CborMap parser permits at most 16 top-level request fields
(including sid) and keys of 1–24 printable, non-space ASCII bytes.
Values are CBOR integers, booleans and definite-length text or byte
strings. Text is valid UTF-8. No arrays, nested maps, tags, null,
floats, indefinite strings or duplicate keys in application requests.
Named method and custom application replies are revalidated against the
same flat-map limits.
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

GPIO group 64: 1 BAD_RESOURCE; 2 reserved (former RESERVED_PIN,
not emitted); 3 UNSUPPORTED; 4 BAD_MODE; 5 BAD_VALUE; 6 NOT_CONFIGURED;
7 WRONG_MODE; 8 FAILED; 9 BUSY.
Group 66: 1 BAD_METHOD (unknown name/index); 2–255 reserved;
256–65535 are application-defined, interpreted in the context of the
named method. Firmware rejects handler-generated group 66 error codes
below 256 as standard INVALID, apart from dispatcher BAD_METHOD errors.
Group 65 code 1 (NO_SESSION) may be returned for any stateful group.
The error group need not equal the request group; the response header
still echoes the request group. A received NO_SESSION invalidates the
session and state cache.

Malformed transport/header may receive no reply. Unknown group, invalid
command route, wrong method operation, and former GPIO RESET give
management NOT_SUPPORTED. Invalid name syntax or missing/extra fields
in a built-in resource request is management INVALID. Unknown
well-formed resource name or descriptor index yields BAD_RESOURCE.
An out-of-range positive integer may be saturated internally at uint16
maximum for semantic rejection, but wrong CBOR types/negative values
are invalid arguments; host validates before encoding.

A provider may fail after side effects; no GPIO error universally proves
non-execution. BUSY is not permission to automatically replay. A named
method or custom handler can execute before its reply is found too
large or invalid. Absence of a successful acknowledgement is not proof
of non-execution. Do not automatically retry an ambiguous mutation.

## 6. Qualification items

| Finding | Client action / open test |
|---|---|
| Packet capacity and serial framing differ in units. | Verify an independent SMP library at exact 128-byte packet boundary and fragment boundaries (89/90/91/92/93-byte packets around the 93 raw-byte limit with framing overhead). Include oversize by one, CRC split prevention and fragmented responses. |
| Server writer uses indefinite maps; strict request subset is narrower than general CBOR. | Qualify chosen codec with actual firmware maps, duplicate keys, malformed/trailing CBOR, and schema-specific exceptions. |
| GPIO/metadata major bumped to 2; methods major is 1. | Check group 65 metadata first and reject old private major versions before issuing incompatible commands. Report lib 0.2.0 independently. |
| Named resources are not hardware pins; no claim query, pin profile, default mapping or RESET. | Validate exact names, capability masks, fixed-function resources, optional MODE and RELEASE; check old numeric-pin maps and command 8 are never sent. Provider owns all state. |
| Named methods use discovered read/write operation, not a caller-chosen arbitrary operation. | Test method-only and mixed groups, reserved keys, 14/15 field boundaries, unknown methods, method errors and wrong operation. |
| Callbacks may fail after side effects; session replacement invokes none. | Test error propagation, lost acknowledgements, stale tokens, reset and fresh session without mutation replay or cleanup callbacks. |
| Native tests include independently generated serial vectors and mock controller tests. | Use automated cross-project regression fixtures and independent Python tests; exercise real USB on the Nano. |

The source review does not establish that a particular third-party Python
SMP client version interoperates, that an AVR build has adequate resource
margin, or that the Nano has been tested on real hardware. These remain
acceptance gates. No firmware changes are proposed in this repository.
