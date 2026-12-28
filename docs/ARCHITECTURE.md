# Implementation architecture

[Documentation index](README.md)

This guide describes the implemented 1.1.0 library. The documents under
[design/](../design/) contain the earlier requirements, protocol review
and proposed architecture.

## Layers

```text
Python application
    |         |                  |               |
 Native GPIO  Arduino view       RPi.GPIO facade  Methods / custom services
    |         |                  |               |
    +---------+------------------+---------------+
                         |
                 PinBridge client
        configuration, discovery, session, locking
                         |
              SMP adapter and CBOR validation
                         |
                 smpclient / smp / cbor2
                         |
                USB serial to PinBridge
                         |
       Sketch-registered hardware / application callbacks
```

The public APIs use one client session and do not implement competing
transport stacks. The RPC proxy delegates to PinBridge.call() within
the bound connection generation; the RPC context manager owns an
ordinary PinBridge instance. The Arduino view delegates directly to native GPIO.
The RPi.GPIO facade translates BCM/BOARD channels through the explicit
mapping; the sketch owns all actual pin assignments and state.

## Source modules

| Module | Responsibility |
|---|---|
| [client.py](../pypinbridge/client.py) | Synchronous connection, contract discovery, session and generation, serialized operations |
| [config.py](../pypinbridge/config.py) | Immutable settings, TOML and mapping validation, BOARD translation |
| [native_gpio.py](../pypinbridge/native_gpio.py) | Named resource capability checks and native GPIO |
| [arduino.py](../pypinbridge/arduino.py) | Arduino-style function names and constants |
| [GPIO.py](../pypinbridge/GPIO.py) | RPi.GPIO compatibility and local setup bindings |
| [rpc.py](../pypinbridge/rpc.py) | Named-method proxy and RPC-only connection lifecycle |
| [services.py](../pypinbridge/services.py) | Resolved custom service handle |
| [models.py](../pypinbridge/models.py) | Immutable discovery records and enums |
| [errors.py](../pypinbridge/errors.py) | Public exception hierarchy and request context |
| [_smp.py](../pypinbridge/_smp.py) | Synchronous adapter over stock smpclient |
| [_codec.py](../pypinbridge/_codec.py) | PinBridge CBOR profile validation around cbor2 |

## Protocol contracts

The initial client targets SMP v2 and the following groups:

| Group | Contract |
|---:|---|
| 0 | Standard SMP OS echo / communication parameters |
| 10 | Standard SMP group enumeration |
| 65 | org.pinbridge.metadata, major 2 (required) |
| 64 | org.pinbridge.gpio, major 2 (optional unless mapping required) |
| 66 | org.pinbridge.methods, major 1 (optional) |
| 256–65535 | Application-defined private services |

The earlier numeric-pin GPIO contract is unsupported. See the
[PinBridge firmware repository](https://github.com/topquark22/PinBridge)
for detailed wire schemas; the authoritative protocol lives there.

The client opens the transport, waits for the bootloader, synchronizes
using a fresh echo value, negotiates packet capacity, enumerates groups,
reads contract and application metadata, validates the application
identity, establishes an eight-byte session token and loads catalogues.
A mapped configuration requires GPIO discovery even if discover_gpio is
False. The catalogue must remain stable during a session generation;
a changed catalogue on refresh is a protocol fault. The token separates
logical sessions but is not authentication or access control.

## SMP and CBOR implementation

The official smpclient library performs transport and request handling,
using its serial Auto mode. Private request types are constructed on
the smp/Pydantic model interface; raw complete responses are retained
so that validation is not defeated by coercion or duplicate-key loss
in ordinary model decoding. The client checks the matching header,
packet length, error envelope and session token. The cbor2 decoder
handles CBOR values; a bounded preflight checks encoded structure,
including nesting, lengths, counts, tags and trailing data, before
decoding. Duplicate map keys are rejected. The private payload
profile is deliberately small; firmware uses TinyCBOR.

For the current Nano, the advertised SMP packet size is 128 bytes.
The pinned serial dependency's Auto mode subtracts four bytes for
serial framing overhead from its sending limit, giving an effective
124-byte request limit. A 128-byte response is accepted. The independent
SMP suite tests the actual firmware's boundary separately.

The adapter uses a single worker thread/event loop for asynchronous
smpclient operations, and the public client serializes calls with a
reentrant lock. Startup echo is the only retried operation. A
communication fault invalidates the session; the library does not
replay previous mutations. Service handles are bound to the connection
generation, and the facade tracks local resource mutation versions so
mixed API calls do not implicitly trust stale setup state.

There is no second serial framing/recovery scanner. Internal serial
buffering, fragment recovery and per-write timing before a complete
packet is returned depend on the pinned transport. The system is not
a hard-real-time interface or a security guarantee against a hostile
serial peer. Application safety, authorization and time-critical
behavior belong in the sketch and system design.

## Development and testing

Install the editable package with the test extra and follow
[Testing](TESTING.md). Tests can inject a compatible transport factory
through the PinBridge constructor; normal use creates the stock serial
transport. Keep the independent smpclient tests distinct from the
public client tests. Add deterministic tests for public behavior and
native controller integration when changing the protocol-facing code,
and verify physical hardware for electrical behavior.

Public API details are described in the [Client API](CLIENT.md),
[GPIO APIs](NATIVE_GPIO.md), [RPi.GPIO compatibility](RPI_GPIO.md),
and [Sketch services](SKETCH_SERVICES.md).
