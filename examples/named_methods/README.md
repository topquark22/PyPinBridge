# Named methods example

The [Arduino sketch](named_methods.ino) exposes two methods on a
Controller object: setThreshold and getThreshold. The
[Python client](named_methods.py) invokes both by name.

1. Install PinBridge and TinyCBOR-Embedded in Arduino IDE.
   Open named_methods.ino, select the classic Nano and its processor
   and serial port, then compile and upload.
2. Close Arduino Serial Monitor. With PyPinBridge installed in your
   Python environment, run from the repository root:

   ```sh
   python examples/named_methods/named_methods.py --port COM3 --threshold 42
   ```

   Substitute the actual port (e.g. /dev/ttyUSB0 on Raspberry Pi).

The script prints the method catalogue, sets the threshold and reads
back 42 using `bridge.rpc.setThreshold(value=42)` and
`bridge.rpc.getThreshold()`. No additional wiring is required. The
same methods can be invoked on an RPC-only client using
`with RPC(port=..., app="ThresholdDemo", appver="1.0.0") as rpc:`.

Application identity: ThresholdDemo, version 1.0.0.

| Method | Operation | Arguments | Result |
|---|---|---|---|
| setThreshold | WRITE | value: integer 0–1023 | None |
| getThreshold | READ | None | value: current threshold |

See [Sketch services](../../docs/SKETCH_SERVICES.md) for details.
