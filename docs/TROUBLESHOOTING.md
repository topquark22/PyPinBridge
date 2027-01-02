# Troubleshooting

[Documentation index](README.md)

## ModuleNotFoundError: No module named 'pypinbridge'

Use the interpreter into which the library was installed. Activate
your virtual environment (or invoke its Python directly), then:

```sh
python -m pip install PyPinBridge
python -c "import pypinbridge; print(pypinbridge.__version__)"
```

For development installations, run `python -m pip install -e .`
from the source checkout instead. An install performed using a different
Python, a new shell without an activated virtual environment, or an
uninstalled checkout can produce this error. Use `python -m pip` instead
of a potentially unrelated pip command.

## Raspberry Pi: externally managed environment

Raspberry Pi OS and other distributions can prevent system-wide pip
installations. Create and activate a virtual environment as shown in
[Getting started](GETTING_STARTED.md). Install PyPinBridge into it; pip
installs smpclient and the remaining dependencies automatically. There
is no need for an apt package named python3-smpclient. Do not bypass
the protection with sudo pip.

## Windows: pydantic-core or maturin build fails

If the installer reports an SOABI such as cpython-312-x86_64-cygwin
and an unsupported platform x86_64-cygwin, the interpreter is Cygwin
Python. The initial dependency toolchain does not support that platform.
Use native Windows CPython and a virtual environment created by that
interpreter (see [Getting started](GETTING_STARTED.md)). Do not
assume an environment named .venv-win already exists.

## Serial port not found or access denied

- Check that the board is connected with a USB data cable and appears
  in the Arduino IDE or Device Manager.
- Unplug/replug the board if the port disappears, then select the
  current port rather than relying on a previous name.
- On Linux, check /dev/ttyUSB* and /dev/ttyACM*; ensure the normal
  user has permission to use the device (see installation guide).
- Close Arduino Serial Monitor, other terminal clients and other Python
  processes using the port before opening PyPinBridge.
- Ensure the actual serial port is in the constructor or TOML file.

## Timeout or startup echo failure

Check whether the correct PinBridge example has been uploaded, the
firmware and client service contracts are compatible (see the
[compatibility matrix](https://github.com/topquark22/PinBridge/blob/main/docs/COMPATIBILITY.md)), and baudrate is correct
(115200 for the current classic Nano firmware). The serial settings
are 8 data bits, no parity, 1 stop bit, no flow control. Do not mix
unframed debugging prints into the PinBridge serial stream.

Some boards reboot when the serial port is opened. The default
boot_delay is 2 seconds; if the board genuinely needs longer, increase
boot_delay and startup_timeout together. Increase request_timeout if a
documented operation genuinely needs more time, not merely to conceal
an unexplained failure. See [Configuration](CONFIGURATION.md).

Use the [independent SMP discovery test](TESTING.md) to isolate the
transport and firmware from the high-level API.

## Incompatible sketch or resource not found

Check the connected application identity, application version and
registered catalogue, for example with the inspection code in the
[Client API](CLIENT.md). The shipped minimal.toml is specific to
Minimal 1.0.0; the Debounce basic_gpio sketch uses BasicGPIO 1.0.0 in
PinBridge 1.2.1 or later (the 1.1.0 and 1.2.0 released sketches report
PinBridge 1.1.0).
The LedDiagnostic sketch also requires its own identity and mapping.
Names are case-sensitive.
The sketch must explicitly register a resource and its capabilities.
Neither an Arduino numeric pin nor a Pi channel is an implicit resource.

Do not suppress application identity or capability checks to force a
mismatched operation. Update the mapping to reflect the intended
sketch contract.

## LED acknowledges but does not visibly blink

An SMP acknowledgement alone is not a pin-level test.

1. On the classic Nano, watch the LED marked L (D13), not the power
   or RX/TX activity LEDs. The latter may flicker when serial packets
   move even if D13 never changes.
2. If necessary, verify the board with the standard Arduino Blink
   sketch, then re-upload the PinBridge sketch before client testing.
3. Run the public blink test with --count 3 --interval 5, making the
   on/off states easy to distinguish.
4. If the result is still unclear, use the separate diagnostic sketch
   and the low-level led_diagnostic.py script described in
   [Testing](TESTING.md). Check that the callback counter increments,
   the requested and read-back values agree, and the current level
   stays consistent over the five-second hold.
5. Verify the physical LED. A correct pin readback does not by itself
   verify that you are looking at the correct LED.

## GPIO.setup fails or input/output requests setup again

Select BCM or BOARD before setup. A BCM mapping is required even
in BOARD mode, and only configured channels are allowed. Fixed-input
pull-up selection must match the sketch; fixed-output direction cannot
be changed. Configurable resources must advertise the requested
capabilities. PUD_DOWN, PWM objects and edge events are unsupported.

Reconnection, native changes to the same resource and the invocation
of sketch methods or custom service commands can invalidate facade
bindings. Perform setup again before using input/output. Use
GPIO.cleanup() to clear bindings and numbering mode before switching
BCM/BOARD modes, then set up the new channels.

## Cleanup or close did not switch off the output

A local-only cleanup just clears facade bookkeeping. RELEASE is an
optional sketch callback, not a guaranteed electrical state. Closing
the serial connection does not invoke it. Write the intended safe
level explicitly while connected, and use a suitable release policy
only if the sketch implements it. Communication failure may prevent
that write; design accordingly.

## Linux: output changes when the serial port closes

Closing PyPinBridge does not send a GPIO write or RELEASE. However,
the USB serial driver can change modem control lines when the port
closes (e.g. with HUPCL, hang up on close), potentially resetting
the board and reinitializing sketch outputs. On a Raspberry Pi
running Debian 12 with a classic Nano, the LED retained its state
after local-only cleanup but switched off when the serial port was
closed. Disabling HUPCL prevented this behavior.

With all serial clients closed, check the setting, substituting the
actual device path (or a persistent device symlink) as appropriate:

```sh
stty -F /dev/ttyUSB0 -a | grep -oE -- '-?hupcl'
```

If it reports hupcl rather than -hupcl, try:

```sh
stty -F /dev/ttyUSB0 -hupcl
```

Restore the original setting after testing if HUPCL was enabled:

```sh
stty -F /dev/ttyUSB0 hupcl
```

Opening the port can still reset some boards. Do not rely on serial
settings or connection closure to establish a safe output state;
explicitly set the intended safe level while connected.

## Message too large or uncertain result

Inspect `bridge.capacity`. The classic Nano's request limit through
the pinned transport is normally 124 bytes including its SMP header;
the response limit is 128 bytes. Shorten arguments or use documented
application-level chunking. The library does not split application
commands itself.

For a timeout, malformed acknowledgement or NO_SESSION, do not
automatically reissue the command. Follow [Errors and recovery](ERRORS.md):
recover explicitly, inspect the application state, and only then
decide whether to repeat the operation.
