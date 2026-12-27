# PyPinBridge

Python client library for [PinBridge](https://github.com/topquark22/PinBridge),
a lightweight SMP-compatible embedded service controller.

PyPinBridge is intended to provide a platform-independent Arduino-facing
resource API over USB serial. The Arduino sketch explicitly registers
named GPIO resources and callable methods; no physical pin is exposed
implicitly. Custom SMP services remain available. A supported subset of
the RPi.GPIO API maps BCM/BOARD channels to explicitly configured resource
names. Neither interface uses native Raspberry Pi GPIO.

Targets PinBridge private GPIO/metadata contracts v2.0 and named method
contract v1.0 (SMP v2). The earlier numeric-pin contract is not supported.

## Design

- [Requirements](design/REQUIREMENTS.md)
- [Protocol and firmware review](design/PROTOCOL_REVIEW.md)
- [Proposed architecture and implementation plan](design/ARCHITECTURE.md)

## Tests

- [SMP client interoperability and physical Nano smoke test](tests/smpclient/README.md)
- [Built-in LED blink test](tests/blink.py)

### Hardware blink test

Upload PinBridge's `examples/minimal` or `examples/basic_gpio` sketch, and
close the Arduino Serial Monitor. With the test dependencies installed
(`python -m pip install -r tests/smpclient/requirements.txt`), run:

```sh
python tests/blink.py --port COM3
```

Use the actual serial port (e.g. `/dev/ttyUSB0` on Linux). On Windows,
use native Windows Python rather than Cygwin Python. The test discovers
the registered `led` resource, then blinks it five times with a half-second
interval and leaves it off. Use `--count` and `--interval` to customize.
This establishes a new PinBridge session and intentionally writes to the
LED; confirm the physical blinks in addition to the reported SMP success.

Status: design and interoperability tests; no Python client implementation yet.
