# PyPinBridge

Python client library for [PinBridge](https://github.com/topquark22/PinBridge),
a lightweight SMP-compatible embedded service controller.

PyPinBridge is intended to provide a platform-independent Arduino-facing
GPIO API over USB serial, including communication with services registered
by the running Arduino sketch. A supported subset of the RPi.GPIO API is
built on the same client for Raspberry Pi applications. Neither interface
uses native Raspberry Pi GPIO.

## Design

- [Requirements](design/REQUIREMENTS.md)
- [Protocol and firmware review](design/PROTOCOL_REVIEW.md)
- [Proposed architecture and implementation plan](design/ARCHITECTURE.md)

Status: design only; no Python implementation yet.
