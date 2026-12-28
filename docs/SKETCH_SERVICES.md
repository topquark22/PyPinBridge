# Sketch methods and custom SMP services

[Documentation index](README.md)

GPIO is only one use of PinBridge. A sketch can expose application logic
through named method callbacks or custom SMP services. The client
does not upload Python to the Arduino or invoke arbitrary unregistered
functions. The sketch explicitly defines, registers and implements
every callable operation.

## Named methods

PinBridge's [named_methods example](https://github.com/topquark22/PinBridge/tree/main/examples/named_methods)
registers the application ThresholdDemo, version 1.0.0. It exposes a
write method setThreshold accepting an integer value from 0 to 1023,
and a read method getThreshold reporting the current value.

```python
from pypinbridge import PinBridge

with PinBridge(port="/dev/ttyUSB0", expected_app="ThresholdDemo",
               expected_appver="1.0.0") as bridge:
    for name, method in bridge.methods().items():
        print(name, method.ops)
    bridge.call("setThreshold", {"value": 42})
    result = bridge.call("getThreshold")
    print(result["value"])
```

The repository also includes [examples/named_methods.py](../examples/named_methods.py):

```sh
python examples/named_methods.py --port /dev/ttyUSB0 --threshold 42
```

For a single invocation with arguments and a return value, see the
[paired RPC example](../examples/rpc/README.md), which includes both the
Arduino sketch and Python client. Its add method returns the sum of two
signed integers in the same call.

`methods(refresh=False)` returns a read-only mapping from names to
MethodInfo records. The ops field is a MethodOperation enum, READ (1)
or WRITE (2). `call(name, arguments=None)` chooses the SMP operation
from the registered declaration and returns a dictionary. Names are
case-sensitive with the same format as GPIO resource names.

A catalogue reveals names and operation types, not argument schemas,
return schemas or side effects. Consult the sketch documentation.
Discovery of named methods itself does not invoke them.

For safety, calling a named method requires the expected application
identity and version to be explicitly configured or confirmed. One can
inspect discovery first, then confirm a *known* contract:

```python
from pypinbridge import PinBridge

with PinBridge(port="/dev/ttyUSB0") as bridge:
    print(bridge.application_info)
    bridge.expect_application("ThresholdDemo", "1.0.0")
    print(bridge.call("getThreshold"))
```

This fails if the connected application does not match. A configured
GPIO mapping's expected application cannot be changed this way.

## Custom services

For more complex services, the sketch can register private SMP groups
(ID 256 or higher). The metadata catalogue describes each service
contract by name and major/minor version.

`service(name, *, major, minor=0, group=None)` resolves exactly one
custom group with that name and major version, and a minor version
at least as high as requested. When several groups match, specify
the numeric group. Standard SMP groups and PinBridge's built-in
groups are not accessed through this custom service API.

The following is hypothetical: it requires a sketch implementing
the indicated org.example.temperature contract, version 1.x.

```python
from pypinbridge import PinBridge

with PinBridge(port="/dev/ttyUSB0") as bridge:
    service = bridge.service("org.example.temperature", major=1)
    print(service.info)
    print(service.read(0))  # Command 0 defined by this example contract.
    service.write(1, {"limit": 42})  # Command 1 defined by this contract.
```

| Service member | Meaning |
|---|---|
| `info` | Resolved immutable ServiceInfo record |
| `read(command, arguments=None)` | Send SMP READ; return result dictionary |
| `write(command, arguments=None)` | Send SMP WRITE; return result dictionary |

The command is an integer from 0 to 255. There is no automatic command
or schema discovery. A matching service version is necessary but the
caller must know the command definitions and validate application results.

## Arguments and results

Methods and custom services exchange small, flat CBOR maps.
Use None (no arguments) or a mapping with the supported values below.
Each key must be a string of 1–24 printable non-space ASCII characters.

| Accepted value | Range or meaning |
|---|---|
| bool | True or False |
| int | −2^63 through 2^64−1 |
| str | Valid UTF-8 text |
| bytes | Binary value |

Floats, None as a field value, arrays, nested maps and tagged values
are not part of this interface. The service defines its own field
names and value constraints.

- Named methods: up to 14 user argument fields. Reserved keys:
  sid, method, rc, err.
- Custom services: up to 15 user argument fields. Reserved keys:
  sid, rc, err.
- Results: up to 15 application fields; the validated session token
  is removed by the client before returning the result dictionary.

The negotiated packet limit includes the 8-byte SMP header, session
token and protocol fields, so the classic Nano's 124-byte effective
request limit will often be more restrictive than the field count.
Keep data small and use contract-defined chunking if required.
The library does not automatically split application messages.

## Side effects and recovery

Calls run the sketch's callback. Even a READ operation can have
application-defined side effects. No ordinary application call is
automatically replayed on communication failure. Check errors and
application state before deciding whether a call should be repeated.

All methods, services and GPIO calls share the same connection. Since
callbacks can change GPIO state, the facade's existing setup bindings
may become invalid; set up the affected channels again before use.
Custom service objects are tied to the session in which they were
resolved. Obtain a fresh service after reconnect.

See [Errors and recovery](ERRORS.md) for remote error handling, and
the [PinBridge repository](https://github.com/topquark22/PinBridge)
for the firmware-side registration API and wire protocol.
