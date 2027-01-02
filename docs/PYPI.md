# PyPinBridge

PyPinBridge is the Python client for [PinBridge](https://github.com/topquark22/PinBridge),
a framework for remote procedure calls (RPC) and discoverable embedded services
over USB serial.

Invoke explicitly registered C++ functions and object methods on an Arduino
or other supported microcontroller, pass typed arguments and receive results.
Discover named methods, resources and versioned custom services. GPIO is
one application of the framework, not its only purpose.

- Native named-resource GPIO and Arduino-style interfaces.
- A supported subset of RPi.GPIO, using an explicit virtual BCM/BOARD mapping.
- Named RPC methods and custom SMP services.
- Synchronous, platform-independent Python API with explicit session recovery.

## Installation

With Python 3.11 or later, in a virtual environment:

```sh
python -m pip install PyPinBridge
```

Use native Windows Python on Windows rather than Cygwin Python.
The runtime dependencies are installed automatically.

## Example

Running the matching RPC demonstration sketch on the microcontroller:

```python
from pypinbridge import RPC

with RPC(port="COM3", app="RpcDemo", appver="1.0.0") as rpc:
    print(rpc.add(a=17, b=25)["result"])
```

Replace COM3 with the actual serial port. The function runs on the
microcontroller and returns its result to Python.

The board must run a compatible PinBridge-enabled sketch. The firmware
and Python package release numbers need not match; see the
[compatibility matrix](https://github.com/topquark22/PinBridge/blob/main/docs/COMPATIBILITY.md).
Consult the
[matching PyPinBridge GitHub release](https://github.com/topquark22/PyPinBridge/releases)
for user guides, examples and tests, and the
[PinBridge firmware releases](https://github.com/topquark22/PinBridge/releases)
for the Arduino library.

MIT licensed. [Source repository](https://github.com/topquark22/PyPinBridge).
