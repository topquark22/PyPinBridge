# PyPinBridge

Python client library for [PinBridge](https://github.com/topquark22/PinBridge),
a lightweight SMP-compatible embedded service controller.

PyPinBridge is intended to provide remote GPIO access over USB serial,
including a supported subset of the RPi.GPIO API, and access to
independently versioned application services. It does not use native
Raspberry Pi GPIO.

## Design

- [Requirements](design/REQUIREMENTS.md)
- [Protocol and firmware review](design/PROTOCOL_REVIEW.md)
- [Proposed architecture and implementation plan](design/ARCHITECTURE.md)

Status: design only; no Python implementation yet.
