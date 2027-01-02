# SMP client interoperability tests

This suite drives the unmodified PinBridge C++ controller and the TinyCBOR
C core through a pseudo-terminal using the published Python **smpclient**
library. No alternative SMP framing, header serializer, serial client
or CBOR codec is implemented by the test. Private commands are ordinary
typed request/response models built on the smp package, and are submitted
through SMPClient.request().

The host fixture uses mock time/Arduino definitions, a real ordered byte
stream and explicitly registered resource, named-method and custom-service
callbacks. It does not depend on a connected Arduino or drive physical pins.
The fixture is not a replacement for AVR compilation or USB hardware testing.

## Native cross-client test

On Linux (Python 3.11+ and a C/C++ compiler), in the PyPinBridge repository:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r tests/smpclient/requirements.txt
bash tests/smpclient/run.sh /path/to/PinBridge /path/to/TinyCBOR-Embedded
```

The runner uses separate checkouts of
[PinBridge](https://github.com/topquark22/PinBridge) and
[TinyCBOR-Embedded](https://github.com/topquark22/TinyCBOR-Embedded)
(1.0.0 or later). It stages the same packaged TinyCBOR dependency as the
native controller tests, builds a temporary server executable and removes
the staged build after the test. The runner passes the expected firmware
version from PinBridge's library.properties to interop.py using
--firmware-version. The native test checks that the reported version matches.
The initial qualification used these revisions:

- PinBridge: `5b0b8aab714454a82fc2a5143bb756c84e0f4803b58ce1a3abca3144dff500d1`
- TinyCBOR: `4b1e8e71924e30b252403a65391f48e4a0cf2240`
- Python 3.12.16, smpclient 7.5.0, smp 4.3.0, cbor2 6.3.0,
  pyserial 3.5, pydantic 2.13.4.

The test intentionally logs a BufferSize override warning and a request
timeout for an oversized packet. Both are expected, and the suite checks
recovery and the absence of an extra service invocation.

## Result of initial qualification

The following results describe the original native fixture. Subsequent
release and development results are consolidated in the shared
[validation record](https://github.com/topquark22/PinBridge/blob/main/docs/VALIDATION.md).

The unmodified firmware passed **92 verified regression transactions and
22 additional smoke transactions**:

- Stock smpclient connection, automatic communication-parameter negotiation,
  OS echo, enumeration count/list/index including final-index and error
  responses.
- SMP v2 response version, operation, group, command, sequence (including
  explicit sequence 255 and wrap to zero), payload length and flags.
- Metadata v2, session creation and replacement, grouped NO_SESSION
  errors without sid, and persistence of resource/provider state after
  session replacement.
- Named GPIO discovery, fixed READ/WRITE, optional MODE, analogue value and
  PWM bounds, explicit RELEASE, unsupported commands and provider errors.
- Named-method discovery and invocation (including void and result maps),
  incorrect operation, unknown name, method-specific error 256, and
  separately registered custom SMP group calls.
- Indefinite-length CBOR response maps and nested standard group-list/error
  structures accepted by the independent client.
- Requests and responses of 89–94 and 124–128 decoded packet bytes,
  including fragmentation boundaries, oversized 129-byte request dropped
  without dispatch, error rc=7 for oversized responses, and recovery.
- Real-serial smoke-test code exercised against the same native PTY.

The existing controller tests were also run independently: 121 SMP
framing vectors, 115 wire transactions and 10,000 malformed-input trials
passed. LeakSanitizer is unsupported in the execution sandbox, so only
leak detection was disabled for that native run; address and undefined
behaviour instrumentation remained enabled.

### Packet capacity

The default smpclient Auto transport accepts PinBridge's reported
buf_size=128 and buf_count=1, then uses an outgoing decoded SMP packet
limit of 124 bytes. It subtracts four bytes for the serial length prefix
and CRC. This is conservative for PinBridge because its framing bytes
are outside the 128-byte SMP packet buffer.

The independent client's explicit BufferSize(133) setting is used only
in the boundary test to send 125–128 bytes and deliberately probe 129.
The server succeeds through 128; 129 is discarded and the subsequent
valid request succeeds. Responses through 128 bytes are accepted by the
client; an oversized result correctly returns the management message-size
error (rc=7). An echo request of 128 bytes, for example, needs a 129-byte
response because the writer emits an indefinite map; the explicit error
is expected rather than a transport incompatibility.

The [OS management parameter specification](https://docs.zephyrproject.org/latest/services/device_mgmt/smp_groups/smp_group_0.html#mcumgr-parameters)
describes buf_size as including the SMP header and CBOR payload. The
[serial transport specification](https://docs.zephyrproject.org/latest/services/device_mgmt/smp_transport.html)
defines the framing overhead separately. PinBridge's reported limit
therefore remains 128; do not inflate it merely to offset an independent
client's conservative accounting. The default client limit is sufficient
for normal command traffic. No TinyCBOR or firmware changes are required
by the observed interoperability results.

## Physical Nano smoke test (Windows or Linux)

Upload a PinBridge 1.1.0 or later sketch, such as examples/minimal,
examples/basic_gpio or examples/named_methods. Close Arduino Serial
Monitor and any other program using the port. Install the test Python
dependencies from the PyPinBridge checkout and run, substituting your
actual port. Separate firmware and TinyCBOR-Embedded checkouts are not needed:

```sh
python -m pip install -r tests/smpclient/requirements.txt
python tests/smpclient/interop.py --port COM3 --discover
```

Opening a serial port can reset the Nano; the smoke path waits two seconds
by default before sending its first random echo. Use --boot-delay to
adjust for a different bootloader. It reads communication parameters,
enumerates groups and checks metadata v2. The optional --discover flag
establishes a fresh logical session (replacing any previous token) and
lists registered resource and method descriptors. Omit --discover to
avoid establishing a new logical session. No hardware callback or
application method is invoked by this smoke path; the sketch's own
normal startup/loop behaviour still applies.

This step exercises real serial hardware, unlike the original native
fixture. Discovery and session tests were subsequently passed on an
actual Nano during 1.1.0 acceptance; see the shared
[validation record](https://github.com/topquark22/PinBridge/blob/main/docs/VALIDATION.md)
for the qualified versions and outstanding tests.

## Direct smpclient LED diagnostic

Use this separate diagnostic to distinguish physical GPIO behaviour from
the high-level PyPinBridge library. Upload examples/minimal or
examples/basic_gpio and close Serial Monitor. Run:

```sh
python tests/smpclient/blink.py --port COM3 --count 3 --interval 5
```

This is the original direct-smpclient blink test, with no PyPinBridge
imports. It verifies the GPIO contract, discovers the writable "led"
resource and requests alternating ON/OFF levels. Each level should be
held for five seconds in this diagnostic. The Nano's RX/TX indicators
may pulse briefly when a command is exchanged; verify the L LED itself
stays on/off as requested. A successful acknowledgement alone does not
confirm physical LED operation.

### Verify actual callback entry and pin readback

If the direct blink test gets acknowledgements but the L LED does not hold
its state, upload the standalone
[led_diagnostic sketch](led_diagnostic/led_diagnostic.ino) to the Nano.
It uses only PinBridge and the standard Arduino API (not GPIOUtils).
To compile this sketch, use PinBridge 1.1.0 or later, which includes
`ResourceBuilder`; PinBridge 1.0.0 does not include it.
The sketch registers a writable "led" and a read-only "ledStatus" method.
The WRITE callback increments a counter at entry, records the requested
value and callback millis(), performs digitalWrite(LED_BUILTIN, ...), then
samples digitalRead(LED_BUILTIN). The status method also samples the pin
at query time. It never writes to the pin and uses no unframed Serial
logging.

Close the Serial Monitor and run from the PyPinBridge checkout:

```sh
python tests/smpclient/led_diagnostic.py --port COM3 --count 3 --interval 5
```

This script uses only smpclient, checks the diagnostic sketch's application
identity and method contract before issuing writes, and queries ledStatus
immediately after each WRITE and again after the hold interval. Expected
output starts with writes=0 on a freshly reset board and increments by
exactly one for each acknowledged WRITE. The requested, after (immediate
readback) and level (current readback) fields should agree. The pin field
reports the compiled LED_BUILTIN number (13 on the classic Nano).
last_ms changes only on WRITE; now_ms records the query time.

- Unchanged write counter: the expected callback entry was not observed.
- Counter increments but after differs: the callback executed, yet the
  Arduino pin readback did not match the requested logic level.
- After matches but level later differs: the pin level changed between
  the samples or the sampled level is otherwise inconsistent.
- Both samples match but the visible LED does not hold: investigate
  the board's LED/pin wiring and indicator identity. Sampled pin logic
  does not prove continuous voltage between samples or LED illumination.

The diagnostic passed a native mock of the actual C++ controller and
sketch, including a forced stuck-low pin fault. AVR compilation and
physical Nano callback entry, stable pin readback and visible LED
operation were subsequently confirmed during 1.1.0 acceptance. See the
shared [validation record](https://github.com/topquark22/PinBridge/blob/main/docs/VALIDATION.md).
Do not treat a successful serial acknowledgement or a brief
serial-indicator flash as confirmation of physical GPIO operation.

## Implications for PyPinBridge

Use smpclient for SMP and serial transport, with the pinned versions as
the initial qualified baseline. Its Auto mode is adequate. Define
PinBridge-specific typed request/response models and verify complete
response headers, application/session identity, declared method operations
and payload schemas. Its protocol error classes can represent custom
group codes using a numeric code type. These are application-layer
checks, not a second SMP client. Manage startup synchronization and
do not retry ambiguous mutations. Avoid logging arbitrary application
payloads in a production client (smpclient can include request data in
exception logs).

The only confirmed difference is the conservative four-byte outgoing
capacity allowance; no incompatibility requiring a firmware change
was found. Retain the existing bounded parser and error semantics, and
run this suite as a regression test when protocol, codec or client
dependencies change.
