"""Exercise the RPi.GPIO-compatible API over the Arduino's serial link."""

import argparse
import math
import sys
from time import sleep

import pypinbridge.GPIO as GPIO
from pypinbridge import MappingEntry


# Explicit mappings for known test sketches, not a default board pinout.
SKETCHES = {
    "minimal": ("Minimal", "1.0.0", "switch"),
    "basic_gpio": ("BasicGPIO", "1.0.0", "button"),
    "basic_gpio_legacy": ("PinBridge", "1.1.0", "button"),
    "led_diagnostic": ("LedDiagnostic", "1.0.0", None),
}


def check_switch(channel):
    input("Release the Nano switch (or leave D2 disconnected), then press Enter: ")
    sleep(0.1)
    if GPIO.input(channel) != GPIO.HIGH:
        raise RuntimeError("Expected HIGH with the switch released")
    input("Press the Nano switch (or jumper D2 to Nano GND), then press Enter: ")
    sleep(0.1)
    if GPIO.input(channel) != GPIO.LOW:
        raise RuntimeError("Expected LOW with the switch pressed")
    input("Release/remove the jumper, then press Enter: ")
    sleep(0.1)
    if GPIO.input(channel) != GPIO.HIGH:
        raise RuntimeError("Expected HIGH again with the switch released")
    print("PASS: switch HIGH -> LOW -> HIGH", flush=True)


def exercise(count, interval, has_switch, interactive=False):
    """Exercise a preconfigured module facade in both numbering modes."""
    for mode, label, switch, led in (
        (GPIO.BCM, "BCM", 17, 18),
        (GPIO.BOARD, "BOARD", 11, 12),
    ):
        GPIO.setmode(mode)
        if GPIO.getmode() != mode:
            raise RuntimeError("Incorrect GPIO numbering mode")
        needs_off = False
        try:
            if has_switch:
                GPIO.setup(switch, GPIO.IN, pull_up_down=GPIO.PUD_UP)
                value = GPIO.input(switch)
                print(f"{label} {switch}: input={value}", flush=True)
                if interactive:
                    check_switch(switch)

            GPIO.setup(led, GPIO.OUT, initial=GPIO.LOW)
            print(f"{label} {led}: output configured", flush=True)
            for i in range(count):
                needs_off = True
                GPIO.output(led, GPIO.HIGH)
                print(f"{label} {led}: {i + 1}/{count} ON", flush=True)
                sleep(interval)
                GPIO.output(led, GPIO.LOW)
                needs_off = False
                print(f"{label} {led}: {i + 1}/{count} OFF", flush=True)
                sleep(interval)
        finally:
            if needs_off:
                try:
                    GPIO.output(led, GPIO.LOW)
                except Exception as exc:
                    print(f"Could not turn the LED off: {exc}", file=sys.stderr)
            GPIO.cleanup()
        if GPIO.getmode() is not None:
            raise RuntimeError("Full cleanup did not clear numbering mode")
        print(f"PASS: {label} setup, LED output and local cleanup", flush=True)
    print("PASS: BCM and BOARD compatibility tests; confirm the LED blinked visibly")


def run(port, sketch, count, interval, boot_delay, interactive):
    app, appver, switch = SKETCHES[sketch]
    mapping = {18: MappingEntry("led", "fixed-output", "local-only")}
    if switch is not None:
        mapping[17] = MappingEntry(switch, "fixed-input", "local-only", "up")
    GPIO.configure(port=port, expected_app=app, expected_appver=appver,
                   mapping=mapping, boot_delay=boot_delay, request_timeout=2.0,
                   startup_timeout=max(5.0, boot_delay + 3.0))
    try:
        exercise(count, interval, switch is not None, interactive)
    finally:
        GPIO.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--sketch", choices=SKETCHES, default="minimal",
                        help="Arduino sketch already uploaded (default: minimal)")
    parser.add_argument("--count", type=int, default=3, help="blinks per numbering mode")
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--boot-delay", type=float, default=2.0)
    parser.add_argument("--check-input", action="store_true",
                        help="interactively verify switch transitions on the Nano")
    args = parser.parse_args()
    if (args.count <= 0 or not math.isfinite(args.interval) or args.interval <= 0
            or not math.isfinite(args.boot_delay) or args.boot_delay < 0):
        parser.error("Use a positive count and interval and a nonnegative boot delay")
    if args.check_input and SKETCHES[args.sketch][2] is None:
        parser.error("The selected LED diagnostic sketch does not register an input")
    try:
        run(args.port, args.sketch, args.count, args.interval, args.boot_delay, args.check_input)
    except KeyboardInterrupt:
        parser.exit(130, "GPIO compatibility test interrupted\n")
    except Exception as exc:
        parser.exit(1, f"FAIL: {exc}\n")


if __name__ == "__main__":
    main()
