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

Status: design and interoperability tests; no Python client implementation yet.
