"""Arduino-style view of the same native named resources."""

from .models import Mode

INPUT = Mode.INPUT
INPUT_PULLUP = Mode.INPUT_PULLUP
OUTPUT = Mode.OUTPUT
LOW = 0
HIGH = 1


class Arduino:
    INPUT = INPUT
    INPUT_PULLUP = INPUT_PULLUP
    OUTPUT = OUTPUT
    LOW = LOW
    HIGH = HIGH

    def __init__(self, gpio):
        self._gpio = gpio

    def pinMode(self, name, mode, initial=None):
        return self._gpio.setup(name, mode, initial)

    def digitalRead(self, name):
        return self._gpio.read(name)

    def digitalWrite(self, name, value):
        return self._gpio.write(name, value)

    def analogRead(self, name):
        return self._gpio.analog_read(name)

    def analogWrite(self, name, duty):
        return self._gpio.pwm(name, duty)

    def release(self, name):
        return self._gpio.release(name)

    def cleanup(self, names):
        return self._gpio.cleanup(names)
