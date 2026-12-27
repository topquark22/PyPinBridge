"""Verify Nano LED callback entry and pin readback using stock smpclient."""

import argparse
import asyncio
import math
import secrets
import sys

import cbor2
from smp import header
from smpclient import SMPClient
from smpclient.requests.os_management import EchoWrite, MCUMgrParametersRead
from smpclient.transport.serial import Auto, SMPSerialTransport

from blink import SID, ContractRead, command, exchange, find_led, write_led


ApplicationRead = command(65, 1, False, (), (("app", str), ("appver", str)))
MethodCount = command(66, 0, False, SID, SID + (("count", int),))
MethodInfo = command(66, 1, False, SID + (("index", int),),
                     SID + (("name", str), ("ops", int)))
STATUS_FIELDS = ("writes", "requested", "after", "level", "pin", "last_ms", "now_ms")
StatusRead = command(66, 2, False, SID + (("method", str),),
                     SID + tuple((name, int) for name in STATUS_FIELDS))


async def verify_sketch(client):
    info = await exchange(client, ContractRead(group=65))
    if (info.name, info.major) != ("org.pinbridge.metadata", 2):
        raise RuntimeError("Incompatible PinBridge metadata contract")
    application = await exchange(client, ApplicationRead())
    if (application.app, application.appver) != ("LedDiagnostic", "1.0.0"):
        raise RuntimeError("Upload tests/smpclient/led_diagnostic/led_diagnostic.ino first")
    info = await exchange(client, ContractRead(group=66))
    if (info.name, info.major) != ("org.pinbridge.methods", 1):
        raise RuntimeError("Incompatible PinBridge named-method contract")


async def verify_status_method(client, sid):
    count = (await exchange(client, MethodCount(sid=sid))).count
    if not 1 <= count <= 255:
        raise RuntimeError("Invalid method count")
    for index in range(count):
        method = await exchange(client, MethodInfo(sid=sid, index=index))
        if method.name == "ledStatus" and method.ops == 1:
            return
    raise RuntimeError("No registered read-only ledStatus method")


async def read_status(client, sid, label):
    reply = await exchange(client, StatusRead(sid=sid, method="ledStatus"))
    # Validate the original CBOR types, not just Pydantic's converted fields.
    values = cbor2.loads(reply.BYTES[header.Header.SIZE:])
    if set(values) != {"sid", *STATUS_FIELDS} or values["sid"] != sid:
        raise RuntimeError("Unexpected LED status response fields/session")
    for field in STATUS_FIELDS:
        limit = 1 if field in ("requested", "after", "level") else (
            255 if field == "pin" else 0xffffffff)
        if type(values[field]) is not int or not 0 <= values[field] <= limit:
            raise RuntimeError(f"Invalid LED status field: {field}")
    print(f"{label}: writes={values['writes']} requested={values['requested']} "
          f"after={values['after']} level={values['level']} pin={values['pin']} "
          f"last_ms={values['last_ms']} now_ms={values['now_ms']}", flush=True)
    return values


def check_status(previous, current, value, *, new_write):
    expected = (previous["writes"] + int(new_write)) & 0xffffffff
    if current["writes"] != expected:
        raise RuntimeError(f"Callback count mismatch: expected {expected}, got {current['writes']}")
    if current["requested"] != value:
        raise RuntimeError("Callback received a different requested value")
    if current["after"] != value:
        raise RuntimeError("Callback ran, but immediate pin readback differs from requested value")
    if current["level"] != value:
        raise RuntimeError("Callback ran, but the current pin level differs from requested value")
    if current["pin"] != previous["pin"]:
        raise RuntimeError("Reported LED pin changed")
    if not new_write and current["last_ms"] != previous["last_ms"]:
        raise RuntimeError("Callback timestamp changed during the hold without a new WRITE")


async def diagnose(port, count, interval, boot_delay):
    transport = SMPSerialTransport(Auto())
    client = SMPClient(transport, port, timeout_s=2.0)
    try:
        await transport.connect(port, 5.0)
        await asyncio.sleep(boot_delay)
        echo = secrets.token_hex(8)
        reply = await exchange(client, EchoWrite(d=echo))
        if reply.r != echo:
            raise RuntimeError("Incorrect echo reply")
        params = await exchange(client, MCUMgrParametersRead())
        transport.initialize(params.buf_size)
        await verify_sketch(client)
        sid = await find_led(client)
        await verify_status_method(client, sid)
        status = await read_status(client, sid, "BASELINE")
        needs_off = False
        try:
            for i in range(count):
                for value in (1, 0):
                    needs_off = True
                    await write_led(client, sid, value)
                    print(f"{i + 1}/{count}: {'ON' if value else 'OFF'} acknowledged", flush=True)
                    after = await read_status(client, sid, "AFTER WRITE")
                    check_status(status, after, value, new_write=True)
                    if value == 0:
                        needs_off = False
                    await asyncio.sleep(interval)
                    held = await read_status(client, sid, "AFTER HOLD ")
                    check_status(after, held, value, new_write=False)
                    elapsed = (held["now_ms"] - after["now_ms"]) & 0xffffffff
                    print(f"Pin level matches at both samples, {elapsed} ms apart", flush=True)
                    status = held
        finally:
            if needs_off:
                try:
                    await write_led(client, sid, 0)
                except Exception as exc:
                    print(f"Could not turn the LED off: {exc}", file=sys.stderr)
        print("PASS: callback entry and both pin samples verified for every write; "
              "confirm the separate visible L LED also held its state")
    finally:
        await client.disconnect()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--count", type=int, default=3)
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--boot-delay", type=float, default=2.0)
    args = parser.parse_args()
    if (args.count <= 0 or not math.isfinite(args.interval) or args.interval <= 0
            or not math.isfinite(args.boot_delay) or args.boot_delay < 0):
        parser.error("Use a positive count and interval and a nonnegative boot delay")
    try:
        asyncio.run(diagnose(args.port, args.count, args.interval, args.boot_delay))
    except KeyboardInterrupt:
        parser.exit(130, "LED diagnostic interrupted\n")
    except Exception as exc:
        parser.exit(1, f"FAIL: {exc}\n")


if __name__ == "__main__":
    main()
