"""Arduino-style view of the same native named resources."""

from .models import Mode

INPUT = Mode.INPUT
INPUT_PULLUP = Mode.INPUT_PULLUP
OUTPUT = Mode.OUTPUT
LOW = 0
HIGH = 1


class Arduino:
    """Provide familiar Arduino-style GPIO methods over registered names.

    Obtain this view from bridge.arduino; it wraps the native GPIO API,
    using the same capabilities, mode/value semantics and exceptions.
    The first argument is the sketch's registered resource name, not
    an Arduino pin number. Obtain a new view after reconnect.
    """

    INPUT = INPUT
    INPUT_PULLUP = INPUT_PULLUP
    OUTPUT = OUTPUT
    LOW = LOW
    HIGH = HIGH

    def __init__(self, gpio):
        """Wrap a NativeGPIO handle; normally obtain the view from bridge.arduino."""
        self._gpio = gpio

    def pinMode(self, name, mode, initial=None):
        """Configure name as INPUT, INPUT_PULLUP or OUTPUT.

        Optional initial is a bool or integer 0/1 for OUTPUT only.
        Returns None. Requires the matching MODE capability.
        """
        return self._gpio.setup(name, mode, initial)

    def digitalRead(self, name):
        """Return the digital level of name as integer LOW (0) or HIGH (1)."""
        return self._gpio.read(name)

    def digitalWrite(self, name, value):
        """Write LOW (0) or HIGH (1) to name and return None.

        Accepts a bool or integer 0/1; does not implicitly configure a pin.
        """
        return self._gpio.write(name, value)

    def analogRead(self, name):
        """Return the sketch's normalized analog reading for name (integer 0-1023)."""
        return self._gpio.analog_read(name)

    def analogWrite(self, name, duty):
        """Write an integer duty of 0-255 to name and return None.

        Requires PWM capability; actual output behavior is sketch-defined.
        """
        return self._gpio.pwm(name, duty)

    def release(self, name):
        """Invoke the optional RELEASE callback for name and return None."""
        return self._gpio.release(name)

    def cleanup(self, names):
        """Release one name or an iterable of unique resource names; return None.

        Requests are sequential, not atomic; a failed dispatch raises
        PartialOperationError without rolling back earlier releases.
        """
        return self._gpio.cleanup(names)
