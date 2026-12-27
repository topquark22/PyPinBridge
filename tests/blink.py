"""Blink the Arduino sketch's registered built-in LED over USB serial."""

import argparse
import math
import sys
from time import sleep

from pypinbridge import Capability, PinBridge, UnsupportedOperationError


def blink(port, count, interval, boot_delay):
    with PinBridge(port, boot_delay=boot_delay, request_timeout=2.0,
                   startup_timeout=max(5.0, boot_delay + 3.0)) as bridge:
        gpio = bridge.gpio
        resource = gpio.resources().get("led")
        if resource is None or not resource.caps & Capability.WRITE:
            raise UnsupportedOperationError("No writable led resource; upload the PinBridge minimal or basic_gpio sketch")
        arduino = bridge.arduino

        print("Found writable led resource", flush=True)
        needs_off = False
        try:
            for i in range(count):
                needs_off = True
                arduino.digitalWrite("led", 1)
                print(f"{i + 1}/{count}: ON", flush=True)
                sleep(interval)
                arduino.digitalWrite("led", 0)
                needs_off = False
                print(f"{i + 1}/{count}: OFF", flush=True)
                sleep(interval)
        finally:
            if needs_off:
                try:
                    arduino.digitalWrite("led", 0)
                except Exception as exc:
                    print(f"Could not turn the LED off: {exc}", file=sys.stderr)
        print("PASS: all LED writes acknowledged; confirm the LED blinked visibly")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="serial port (e.g. COM3 or /dev/ttyUSB0)")
    parser.add_argument("--count", type=int, default=5, help="number of blinks (default: 5)")
    parser.add_argument("--interval", type=float, default=0.5,
                        help="seconds for each ON and OFF phase (default: 0.5)")
    parser.add_argument("--boot-delay", type=float, default=2.0,
                        help="seconds to wait for the bootloader (default: 2)")
    args = parser.parse_args()
    if (args.count <= 0 or not math.isfinite(args.interval) or args.interval <= 0
            or not math.isfinite(args.boot_delay) or args.boot_delay < 0):
        parser.error("Use a positive count and interval and a nonnegative boot delay")
    try:
        blink(args.port, args.count, args.interval, args.boot_delay)
    except KeyboardInterrupt:
        parser.exit(130, "Blink test interrupted\n")
    except Exception as exc:
        parser.exit(1, f"FAIL: {exc}\n")


if __name__ == "__main__":
    main()
