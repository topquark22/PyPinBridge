"""Invoke the registered ThresholdDemo sketch methods."""

import argparse

from pypinbridge import PinBridge


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--threshold", type=int, required=True)
    args = parser.parse_args()
    with PinBridge(port=args.port, expected_app="ThresholdDemo",
                   expected_appver="1.0.0", discover_gpio=False) as bridge:
        print(bridge.methods())
        bridge.call("setThreshold", {"value": args.threshold})
        print(bridge.call("getThreshold")["value"])


if __name__ == "__main__":
    main()
