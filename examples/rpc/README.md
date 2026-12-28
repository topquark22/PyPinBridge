# RPC example: call a method and receive its result

This example pairs an Arduino sketch with a Python client. Python sends
two integers to the Arduino, the Arduino calls its own C++ function
`add(a, b)`, and Python receives the result in the same RPC transaction.

## Run the example

1. Install the PinBridge and TinyCBOR-Embedded Arduino libraries.
   Open [rpc.ino](rpc.ino) in Arduino IDE, select the classic Arduino Nano
   and its processor and serial port, then compile and upload. No additional
   GPIO wiring is needed.
2. Close the Arduino Serial Monitor. From the PyPinBridge repository root,
   with PyPinBridge installed in your Python environment, run:

   ```sh
   python examples/rpc/rpc.py --port COM3 17 25
   ```

   On Linux or Raspberry Pi, substitute the actual serial port, e.g.:

   ```sh
   python examples/rpc/rpc.py --port /dev/ttyUSB0 -12 5
   ```

   Expected output for the first command:

   ```text
   17 + 25 = 42
   ```

## Method contract

Application identity: RpcDemo, version 1.0.0.

| Method | Operation | Arguments | Result |
|---|---|---|---|
| add | READ | a, b: signed 16-bit integers (−32768 to 32767) | result: signed 32-bit sum |

The sketch registers the method before starting PinBridge. Its callback
validates the argument count, types and ranges, calls the ordinary C++
function, and writes the result to the reply. Both operands are widened
before addition, so even on an AVR with 16-bit int, the sum cannot overflow.

Malformed arguments return management error 3. The client also checks its
command-line operands before connecting to the board.

The RPC-only client opens one connection for the block and automatically
closes it on exit:

```python
from pypinbridge import RPC

with RPC(port="COM3", app="RpcDemo", appver="1.0.0") as rpc:
    result = rpc.add(a=17, b=25)
    print(result["result"])
```

With an existing PinBridge connection, the same call is
`bridge.rpc.add(a=17, b=25)`. The explicit
`bridge.call("add", {"a": 17, "b": 25})` form remains supported.

The method is declared ServiceRead because it has no side effects.
PyPinBridge discovers the method and chooses the SMP operation automatically.
No separate read request is needed to retrieve the result. PinBridge executes
the C++ callback synchronously during bridge.update() in the Arduino loop.

See [Sketch services](../../docs/SKETCH_SERVICES.md) for the client API.
