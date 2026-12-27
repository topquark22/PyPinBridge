"""Read the Minimal sketch's switch and write its LED using RPi.GPIO syntax."""

import argparse

import pypinbridge.GPIO as GPIO


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", help="application-specific TOML file")
    parser.add_argument("--board", action="store_true", help="use BOARD instead of BCM numbering")
    args = parser.parse_args()
    GPIO.configure(config=args.config)
    GPIO.setmode(GPIO.BOARD if args.board else GPIO.BCM)
    switch, led = (11, 12) if args.board else (17, 18)
    try:
        GPIO.setup(switch, GPIO.IN, pull_up_down=GPIO.PUD_UP)
        GPIO.setup(led, GPIO.OUT)
        GPIO.output(led, GPIO.input(switch))
        GPIO.cleanup()
    finally:
        GPIO.close()


if __name__ == "__main__":
    main()
