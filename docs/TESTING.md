# Testing

[Documentation index](README.md)

Use the correct level of test for the question being investigated.
All tests requiring a physical board are explicit scripts, not
ordinary hardware-independent pytest tests. See the shared
[validation record](https://github.com/topquark22/PinBridge/blob/main/docs/VALIDATION.md)
for recorded results for both repositories.

## Automated client tests

From the PyPinBridge checkout, in the selected Python environment:

```sh
python -m pip install -e ".[test]"
python -m pytest
```

[tests/test_client.py](../tests/test_client.py) exercises the public
APIs, catalogue/contract validation, malformed responses, timeouts,
configuration, mapping, stale handles and failure handling using
controlled fixtures. No physical Arduino is required.

## Native C++ integration

On Linux with a C/C++ toolchain, obtain separate checkouts of
[PinBridge](https://github.com/topquark22/PinBridge) and
[TinyCBOR-Embedded](https://github.com/topquark22/TinyCBOR-Embedded)
(1.0.0 or later). Run:

```sh
bash tests/run-native.sh /path/to/PinBridge /path/to/TinyCBOR-Embedded
```

The runner builds the native PinBridge controller fixture and
[tests/test_native.py](../tests/test_native.py) exercises the real
C++/TinyCBOR code across a pseudo-terminal using the Python library.
Mock hardware callbacks do not prove physical AVR pin operation.

## Independent smpclient interoperability

This tests the existing SMP library directly, without the public
PyPinBridge client, to distinguish SMP/firmware problems from client API
problems:

```sh
python -m pip install -r tests/smpclient/requirements.txt
bash tests/smpclient/run.sh /path/to/PinBridge /path/to/TinyCBOR-Embedded
```

See [the low-level test guide](../tests/smpclient/README.md) for
qualification versions, acceptance results and boundary tests. Keep
these tests independent of the high-level library.

## Physical board tests

For all tests below, upload the specified PinBridge sketch, close
Arduino Serial Monitor, select the actual serial port and use the
Python environment where the package/dependencies are installed.
The example port is /dev/ttyUSB0; substitute COM3 or another port
as appropriate. Run commands from the repository root.

### Public client: LED blink

Upload PinBridge's Minimal or basic_gpio sketch.

```sh
python tests/blink.py --port /dev/ttyUSB0
python tests/blink.py --port /dev/ttyUSB0 --count 3 --interval 5
```

[tests/blink.py](../tests/blink.py) discovers the registered led
resource and writes alternating levels. The default is five blinks,
each half a second on and half a second off. Successful completion
leaves the LED off; the script attempts to switch it off if interrupted
while the session is usable. Observe the actual L LED on the Nano.
The power and RX/TX LEDs are not the indicators under test.

### RPi.GPIO facade: BCM, BOARD and input

Upload PinBridge's Minimal sketch and run:

```sh
python tests/rpi_gpio.py --port /dev/ttyUSB0 --check-input
```

[tests/rpi_gpio.py](../tests/rpi_gpio.py) explicitly maps BCM 17
(BOARD 11) to switch and BCM 18 (BOARD 12) to led. It tests
both numbering modes and reads the input in each mode. The optional
--check-input prompts for HIGH/LOW/HIGH verification. With no
conflicting circuitry and the correct sketch running, press the
switch or briefly jumper Nano D2 to Nano GND as prompted.
Do not wire the Raspberry Pi header to any of these channels.
The Nano is connected over USB.

Additional options:

| Option | Meaning |
|---|---|
| --sketch minimal | Default, application Minimal 1.0.0, switch/led |
| --sketch basic_gpio | BasicGPIO 1.0.0 (Debounce button/led, PinBridge 1.2.1 or later) |
| --sketch basic_gpio_legacy | PinBridge 1.1.0 (earlier Debounce sketch) |
| --sketch led_diagnostic | LedDiagnostic 1.0.0, output only |
| --count | Number of blinks per numbering mode (default 3) |
| --interval | On/off interval in seconds (default 0.5) |
| --boot-delay | Boot wait in seconds (default 2.0) |
| --check-input | Interactive input check (not available for led_diagnostic) |

Cleanup of the local bindings does not change the remote LED; the
test explicitly leaves it off on successful completion.

### Direct SMP transport and LED diagnostics

If high-level operations behave unexpectedly, first verify discovery:

```sh
python tests/smpclient/interop.py --port /dev/ttyUSB0 --discover
```

The discovery smoke test performs protocol discovery/session operations.
To deliberately drive the registered LED with the independent client,
run the low-level blink test with an appropriate sketch:

```sh
python tests/smpclient/blink.py --port /dev/ttyUSB0 --count 3 --interval 5
```

To establish whether the GPIO callback is actually invoked on the Nano,
upload the separate [LED diagnostic sketch](../tests/smpclient/led_diagnostic/led_diagnostic.ino)
and run:

```sh
python tests/smpclient/led_diagnostic.py --port /dev/ttyUSB0 --count 3 --interval 5
```

This test checks the ledStatus named method: callback entry count,
requested value, value read after writing, current pin level, pin
number and timestamps. Every write is acknowledged and independently
sampled both immediately and after the hold interval. On success,
the requested pin remains at that level across the two samples.
Verify the visible L LED too; the diagnostic cannot see the board.
See the [low-level guide](../tests/smpclient/README.md) for full details.

### Sketch methods

Upload [named_methods.ino](../examples/named_methods/named_methods.ino), then run:

```sh
python examples/named_methods/named_methods.py --port /dev/ttyUSB0 --threshold 42
```

This deliberately changes the ThresholdDemo sketch's threshold and reads
it back. Other custom service tests require a sketch implementing the
corresponding service contract.

### RPC function call

Upload [rpc.ino](../examples/rpc/rpc.ino), then close Arduino Serial
Monitor. No additional GPIO wiring is needed. Run the Python client
against the actual serial port:

```sh
python examples/rpc/rpc.py --port /dev/ttyUSB0 17 25
python examples/rpc/rpc.py --port /dev/ttyUSB0 -12 5
python examples/rpc/rpc.py --port /dev/ttyUSB0 32767 32767
python examples/rpc/rpc.py --port /dev/ttyUSB0 -32768 -32768
```

Expected output from the four commands, respectively:

```text
17 + 25 = 42
-12 + 5 = -7
32767 + 32767 = 65534
-32768 + -32768 = -65536
```

This exercises the RPC-only client, application identity validation
(RpcDemo 1.0.0), signed arguments and the returned 32-bit sum from the
Arduino's C++ function. The boundary cases verify that the addition
is not limited to a signed 16-bit result on the classic Nano.
See the [RPC example guide](../examples/rpc/README.md) for details.

## Acceptance status

The shared [validation record](https://github.com/topquark22/PinBridge/blob/main/docs/VALIDATION.md)
consolidates automated, AVR compilation, physical and packaging
results by release. PinBridge and PyPinBridge 1.1.0 acceptance included
physical GPIO, ADC, PWM, named methods, RPC, custom services and USB
disconnect/recovery, including the confirmed Raspberry Pi BCM/BOARD
blink and interactive switch-input tests. The 1.2.1 development native
regression was also successful; AVR and physical acceptance for that
firmware have not yet been repeated. macOS library execution is
untested. The native mock and independent SMP tests do not replace
testing actual wiring, electrical behavior and timing.
