"""Call an Arduino function and print its return value."""

import argparse

from pypinbridge import PinBridge


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("a", type=int)
    parser.add_argument("b", type=int)
    args = parser.parse_args()
    if not (-32768 <= args.a <= 32767 and -32768 <= args.b <= 32767):
        parser.error("a and b must be signed 16-bit integers")
    with PinBridge(port=args.port, expected_app="RpcDemo",
                   expected_appver="1.0.0", discover_gpio=False) as bridge:
        result = bridge.call("add", {"a": args.a, "b": args.b})
        print(f"{args.a} + {args.b} = {result['result']}")


if __name__ == "__main__":
    main()
