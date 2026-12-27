"""Blink the Arduino sketch's registered built-in LED over USB serial."""

import argparse
import asyncio
from functools import cache
import math
import secrets
import sys
from typing import ClassVar

from pydantic import create_model
from smp import error, header, message
from smpclient import SMPClient
from smpclient.generics import error_v1, error_v2, success
from smpclient.requests.os_management import EchoWrite, MCUMgrParametersRead
from smpclient.transport.serial import Auto, SMPSerialTransport


@cache
def command(group, number, write, request_fields, response_fields):
    """Define private commands using the stock SMP request/response models."""
    request_base = message.WriteRequest if write else message.ReadRequest
    response_base = message.WriteResponse if write else message.ReadResponse

    def base(name, parent):
        return type(name, (parent,), {
            "__module__": __name__,
            "_GROUP_ID": group,
            "_COMMAND_ID": number,
            "_OP": header.OP.WRITE_RSP if write else header.OP.READ_RSP,
        })

    response = create_model(
        "Response", __base__=base("ResponseBase", response_base),
        **{name: (typ, ...) for name, typ in response_fields},
    )
    request_base = type("RequestBase", (request_base,), {
        "__module__": __name__,
        "__annotations__": {
            "_Response": ClassVar[type],
            "_ErrorV1": ClassVar[type],
            "_ErrorV2": ClassVar[type],
        },
        "_GROUP_ID": group,
        "_COMMAND_ID": number,
        "_Response": response,
        "_ErrorV1": base("ManagementError", error.ErrorV1),
        "_ErrorV2": base("GroupError", error.ErrorV2[int]),
    })
    return create_model(
        "Request", __base__=request_base,
        **{name: (typ, ...) for name, typ in request_fields},
    )


SID = (("sid", bytes),)
ContractRead = command(65, 2, False, (("group", int),),
                       (("name", str), ("major", int), ("minor", int)))
SessionWrite = command(65, 3, True, SID, SID)
ResourceCount = command(64, 0, False, SID, SID + (("count", int),))
ResourceInfo = command(64, 1, False, SID + (("index", int),),
                       SID + (("name", str), ("caps", int)))
LedWrite = command(64, 4, True, SID + (("name", str), ("value", int)), SID)


async def exchange(client, request):
    reply = await client.request(request)
    if (reply.header.sequence != request.header.sequence
            or reply.header.group_id != request.header.group_id
            or reply.header.command_id != request.header.command_id
            or reply.header.op != request.header.op + 1
            or reply.header.version != header.Version.V2
            or reply.header.flags != 0
            or reply.header.length != len(reply.BYTES) - header.Header.SIZE):
        raise RuntimeError("Unexpected SMP response header")
    if not success(reply):
        if error_v1(reply):
            raise RuntimeError(f"SMP error: rc={int(reply.rc)}")
        if error_v2(reply):
            raise RuntimeError(f"SMP group {int(reply.err.group)}: rc={int(reply.err.rc)}")
        raise RuntimeError("Unexpected SMP response")
    if hasattr(request, "sid") and reply.sid != request.sid:
        raise RuntimeError("Unexpected session token")
    return reply


async def find_led(client):
    for group, name in ((65, "org.pinbridge.metadata"), (64, "org.pinbridge.gpio")):
        info = await exchange(client, ContractRead(group=group))
        if info.name != name or info.major != 2:
            raise RuntimeError(f"Incompatible contract for SMP group {group}")

    sid = secrets.token_bytes(8)
    await exchange(client, SessionWrite(sid=sid))
    count = (await exchange(client, ResourceCount(sid=sid))).count
    if not 1 <= count <= 255:
        raise RuntimeError("Invalid GPIO resource count")
    for index in range(count):
        resource = await exchange(client, ResourceInfo(sid=sid, index=index))
        if resource.name == "led":
            if not resource.caps & 2:
                raise RuntimeError("The led resource does not support WRITE")
            return sid
    raise RuntimeError("No registered led resource; upload the PinBridge minimal or basic_gpio sketch")


async def write_led(client, sid, value):
    await exchange(client, LedWrite(sid=sid, name="led", value=value))


async def blink(port, count, interval, boot_delay):
    transport = SMPSerialTransport(Auto())
    client = SMPClient(transport, port, timeout_s=2.0)
    try:
        # Opening the serial port may reset the Nano.
        await transport.connect(port, 5.0)
        await asyncio.sleep(boot_delay)
        echo = secrets.token_hex(8)
        reply = await exchange(client, EchoWrite(d=echo))
        if reply.r != echo:
            raise RuntimeError("Unexpected echo reply")
        params = await exchange(client, MCUMgrParametersRead())
        transport.initialize(params.buf_size)
        sid = await find_led(client)

        print("Found writable led resource", flush=True)
        needs_off = False
        try:
            for i in range(count):
                needs_off = True
                await write_led(client, sid, 1)
                print(f"{i + 1}/{count}: ON", flush=True)
                await asyncio.sleep(interval)
                await write_led(client, sid, 0)
                needs_off = False
                print(f"{i + 1}/{count}: OFF", flush=True)
                await asyncio.sleep(interval)
        finally:
            if needs_off:
                try:
                    await write_led(client, sid, 0)
                except Exception as exc:
                    print(f"Could not turn the LED off: {exc}", file=sys.stderr)
        print("PASS: all LED writes acknowledged; confirm the LED blinked visibly")
    finally:
        await client.disconnect()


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
        asyncio.run(blink(args.port, args.count, args.interval, args.boot_delay))
    except KeyboardInterrupt:
        parser.exit(130, "Blink test interrupted\n")
    except Exception as exc:
        parser.exit(1, f"FAIL: {exc}\n")


if __name__ == "__main__":
    main()
