"""Exercise unmodified PinBridge firmware against installed smpclient over a PTY."""
import argparse
import asyncio
from contextlib import asynccontextmanager, contextmanager
from functools import cache
from importlib.metadata import version
import os
import secrets
import subprocess
import sys
from typing import ClassVar

import cbor2
from pydantic import create_model
from smp import error, header, message
from smpclient import SMPClient
from smpclient.generics import error_v1, error_v2, success
from smpclient.requests.enumeration_management import (
    CountSupportedGroups, GroupDetails, GroupId, ListSupportedGroups,
)
from smpclient.requests.os_management import EchoWrite, MCUMgrParametersRead
from smpclient.transport.serial import Auto, BufferSize, SMPSerialTransport


SID = b"test-sid"
OTHER_SID = b"next-sid"
transactions = 0


@cache
def model_types(group, command, write, request_fields, response_fields):
    """Use smp's models, not another implementation of its header or CBOR."""
    request_base = message.WriteRequest if write else message.ReadRequest
    response_base = message.WriteResponse if write else message.ReadResponse

    def base(name, parent):
        return type(name, (parent,), {
            "__module__": __name__,
            "_GROUP_ID": group,
            "_COMMAND_ID": command,
            "_OP": header.OP.WRITE_RSP if write else header.OP.READ_RSP,
        })

    response = create_model(
        "Response", __base__=base("ResponseBase", response_base),
        **{key: (typ, ...) for key, typ in response_fields},
    )
    management_error = base("ManagementError", error.ErrorV1)
    group_error = base("GroupError", error.ErrorV2[int])
    request_base = type("RequestBase", (request_base,), {
        "__module__": __name__,
        "__annotations__": {
            "_Response": ClassVar[type],
            "_ErrorV1": ClassVar[type],
            "_ErrorV2": ClassVar[type],
        },
        "_GROUP_ID": group,
        "_COMMAND_ID": command,
        "_Response": response,
        "_ErrorV1": management_error,
        "_ErrorV2": group_error,
    })
    return create_model(
        "Request", __base__=request_base,
        **{key: (typ, ...) for key, typ in request_fields},
    )


def request(group, command, payload, response_fields=(), *, write=False):
    model = model_types(
        group, command, write,
        tuple((key, type(value)) for key, value in payload.items()),
        tuple(response_fields),
    )
    return model(**payload)


async def exchange(client, req, *, expected=None, rc=None, grouped=None):
    global transactions
    reply = await client.request(req)
    transactions += 1
    assert reply.header.sequence == req.header.sequence
    assert reply.header.group_id == req.header.group_id
    assert reply.header.command_id == req.header.command_id
    assert reply.header.op == req.header.op + 1
    assert reply.header.version == header.Version.V2
    assert reply.header.flags == 0
    assert reply.header.length == len(reply.BYTES) - header.Header.SIZE
    payload = cbor2.loads(reply.BYTES[header.Header.SIZE:])
    if rc is not None:
        assert error_v1(reply) and int(reply.rc) == rc, reply
        assert payload == {"rc": rc}, payload
    elif grouped is not None:
        assert error_v2(reply), reply
        assert (int(reply.err.group), int(reply.err.rc)) == grouped, reply
        assert payload == {"err": {"group": grouped[0], "rc": grouped[1]}}
    else:
        assert success(reply), reply
        assert expected is None or payload == expected, (payload, expected)
    return reply


@contextmanager
def endpoint(binary):
    import pty  # PTY fixture is Unix-only; hardware smoke works on Windows.

    master, slave = pty.openpty()
    process = subprocess.Popen([binary], stdin=master, stdout=master)
    os.close(master)
    try:
        yield os.ttyname(slave)
        assert process.poll() is None
    finally:
        os.close(slave)
        process.terminate()
        process.wait(timeout=5)


@asynccontextmanager
async def connected(binary, strategy):
    with endpoint(binary) as port:
        transport = SMPSerialTransport(strategy)
        client = SMPClient(transport, port, timeout_s=2.0)
        try:
            await client.connect()
            yield client, transport
        finally:
            await client.disconnect()


async def establish(client, sid=SID):
    await exchange(
        client, request(65, 3, {"sid": sid}, (("sid", bytes),), write=True),
        expected={"sid": sid},
    )


async def private(client, group, command, payload=None, result=None, *,
                  write=False, sid=SID, rc=None, grouped=None):
    payload = {"sid": sid, **(payload or {})}
    expected = {"sid": sid, **(result or {})}
    return await exchange(
        client, request(group, command, payload,
                        tuple((k, type(v)) for k, v in expected.items()), write=write),
        expected=expected, rc=rc, grouped=grouped,
    )


async def basic(binary, firmware_version):
    async with connected(binary, Auto()) as (client, transport):
        params = await exchange(client, MCUMgrParametersRead(),
                                expected={"buf_size": 128, "buf_count": 1})
        assert params.buf_size == 128
        print(f"Auto: advertised buf_size={params.buf_size}, "
              f"client max_unencoded_size={transport.max_unencoded_size}", flush=True)
        assert transport.max_unencoded_size == 124
        for seq in (254, 255, 0):
            await exchange(client, EchoWrite(d="PinBridge", sequence=seq),
                           expected={"r": "PinBridge"})
        groups = [0, 10, 64, 65, 66, 256]
        await exchange(client, CountSupportedGroups(), expected={"count": len(groups)})
        await exchange(client, ListSupportedGroups(), expected={"groups": groups})
        await exchange(client, GroupId(), expected={"group": groups[0]})
        for index, group in enumerate(groups):
            expect = {"group": group}
            if index == len(groups) - 1:
                expect["end"] = True
            await exchange(client, GroupId(index=index), expected=expect)
        await exchange(client, GroupId(index=len(groups)), rc=5)
        await exchange(client, GroupDetails(), rc=8)

        for group, name, major in [
            (65, "org.pinbridge.metadata", 2), (64, "org.pinbridge.gpio", 2),
            (66, "org.pinbridge.methods", 1), (256, "org.pinbridge.test", 1),
        ]:
            expected = {"name": name, "major": major, "minor": 0}
            await exchange(client, request(65, 2, {"group": group},
                                          tuple((k, type(v)) for k, v in expected.items())),
                           expected=expected)
        await exchange(client, request(65, 0, {}, (("arch", str), ("lib", str))),
                       expected={"arch": "AVR", "lib": firmware_version})
        await exchange(client, request(65, 1, {}, (("app", str), ("appver", str))),
                       expected={"app": "InteropTest", "appver": "1.0.0"})

        await private(client, 64, 0, result={"count": 3}, grouped=(65, 1))
        await establish(client)
        await private(client, 64, 0, result={"count": 3})
        for index, name, caps in [(0, "button", 1), (1, "led", 2), (2, "channel", 207)]:
            await private(client, 64, 1, {"index": index}, {"name": name, "caps": caps})
        await private(client, 64, 1, {"index": 3}, {"name": "", "caps": 0},
                      grouped=(64, 1))
        await private(client, 64, 3, {"name": "button"}, {"value": 1})
        await private(client, 64, 4, {"name": "led", "value": 1}, write=True)
        await private(client, 64, 2, {"name": "led", "mode": 2},
                      write=True, grouped=(64, 3))
        await private(client, 64, 7, {"name": "led"}, write=True, grouped=(64, 3))
        await private(client, 64, 3, {"name": "notRegistered"}, {"value": 0},
                      grouped=(64, 1))
        await private(client, 64, 3, {"name": "channel"}, {"value": 0}, grouped=(64, 6))
        await private(client, 64, 2, {"name": "channel", "mode": 2, "value": 1}, write=True)
        await private(client, 64, 3, {"name": "channel"}, {"value": 1})
        await private(client, 64, 4, {"name": "channel", "value": 0}, write=True)
        await private(client, 64, 5, {"name": "channel"}, {"value": 1023})
        await private(client, 64, 6, {"name": "channel", "duty": 255}, write=True)
        await private(client, 64, 6, {"name": "channel", "duty": 256},
                      write=True, grouped=(64, 5))
        await private(client, 64, 8, write=True, rc=8)

        await private(client, 66, 0, result={"count": 2})
        await private(client, 66, 1, {"index": 0}, {"name": "setThreshold", "ops": 2})
        await private(client, 66, 1, {"index": 1}, {"name": "getThreshold", "ops": 1})
        await private(client, 66, 2, {"method": "setThreshold", "value": 42}, write=True)
        await private(client, 66, 2, {"method": "getThreshold"}, {"value": 42})
        await private(client, 66, 2, {"method": "setThreshold", "value": 1024},
                      write=True, grouped=(66, 256))
        await private(client, 66, 2, {"method": "getThreshold"}, {"value": 42})
        await private(client, 66, 2, {"method": "missing"}, grouped=(66, 1))
        await private(client, 66, 2, {"method": "getThreshold"}, write=True, rc=8)

        await private(client, 256, 0, result={"calls": 0, "led": True, "duty": 255})
        # A fresh session must not reset or release provider state.
        await establish(client, OTHER_SID)
        await private(client, 64, 3, {"name": "channel"}, {"value": 0}, grouped=(65, 1))
        await private(client, 64, 3, {"name": "channel"}, {"value": 0}, sid=OTHER_SID)
        await private(client, 66, 2, {"method": "getThreshold"}, {"value": 42}, sid=OTHER_SID)
        await private(client, 256, 0, result={"calls": 0, "led": True, "duty": 255},
                      sid=OTHER_SID)
        await private(client, 64, 7, {"name": "channel"}, write=True, sid=OTHER_SID)
        await private(client, 64, 3, {"name": "channel"}, {"value": 0},
                      grouped=(64, 6), sid=OTHER_SID)

        # Auto mode's 124-byte limit is a local restriction, not a firmware failure.
        req = sized_request(124, OTHER_SID)
        await exchange(client, req, expected={"sid": OTHER_SID, "size": len(req.b)})
        try:
            await client.request(sized_request(125, OTHER_SID))
        except ValueError as exc:
            assert "maximum unencoded size" in str(exc)
        else:
            raise AssertionError("Expected local 125-byte limit rejection")
        await private(client, 256, 0, result={"calls": 1, "led": True, "duty": 255},
                      sid=OTHER_SID)
        print("PASS: typed standard commands, private services, errors, session renewal, "
              "and Auto 124-byte limit", flush=True)


def sized_request(size, sid):
    for n in range(120):
        req = request(256, 1, {"sid": sid, "b": bytes(n)},
                      (("sid", bytes), ("size", int)), write=True)
        if len(req.BYTES) == size:
            return req
    raise AssertionError(f"No matching size {size}")


async def boundaries(binary):
    # Explicitly override the conservative client accounting ONLY in
    # this test, to measure the existing server's real packet capacity.
    # 133 permits a deliberately oversized 129-byte request.
    async with connected(binary, BufferSize(133)) as (client, transport):
        await establish(client)
        lengths = [89, 90, 91, 92, 93, 94, 124, 125, 126, 127, 128]
        for length in lengths:
            req = sized_request(length, SID)
            await exchange(client, req, expected={"sid": SID, "size": len(req.b)})
        await private(client, 256, 0, result={"calls": len(lengths), "led": False, "duty": 0})
        try:
            await client.request(sized_request(129, SID))
        except TimeoutError:
            print("129-byte request: dropped, as required by server bound", flush=True)
        else:
            raise AssertionError("Oversized request should time out")
        # Check recovery and that the oversized request did not execute.
        await private(client, 256, 0, result={"calls": len(lengths), "led": False, "duty": 0})

        # Server writer emits an indefinite-length top map (+1 byte).
        # Exercise exact response sizes, independent of outgoing request limit.
        for length in lengths:
            n = next(n for n in range(120)
                     if 8 + len(cbor2.dumps({"sid": SID, "b": bytes(n)})) + 1 == length)
            reply = await private(client, 256, 2, {"n": n}, {"b": bytes(n)})
            assert len(reply.BYTES) == length
        n = next(n for n in range(120)
                 if 8 + len(cbor2.dumps({"sid": SID, "b": bytes(n)})) + 1 == 129)
        await private(client, 256, 2, {"n": n}, {"b": bytes(n)}, rc=7)
        for length in (124, 125, 126, 127, 128):
            # A definite one-field echo request is one byte shorter than
            # the firmware's indefinite one-field echo response.
            req = next(EchoWrite(d="x" * n) for n in range(120)
                       if len(EchoWrite(d="x" * n).BYTES) == length)
            if length == 128:
                await exchange(client, req, rc=7)
            else:
                reply = await exchange(client, req, expected={"r": req.d})
                assert len(reply.BYTES) == length + 1
        await exchange(client, EchoWrite(d="recover"), expected={"r": "recover"})
        print("PASS: requested and returned packet sizes 89–94, 124–128; "
              "129-byte request discarded; oversized reply returned rc=7", flush=True)


async def smoke(port, boot_delay, discover):
    """Opt-in hardware test; never configure, write, release or CALL a resource."""
    transport = SMPSerialTransport(Auto())
    client = SMPClient(transport, port, timeout_s=2.0)
    try:
        # Let the Nano bootloader finish before sending the first request.
        # Use the public transport and SMPClient request APIs throughout.
        await transport.connect(port, 5.0)
        await asyncio.sleep(boot_delay)
        echo = secrets.token_hex(8)
        await exchange(client, EchoWrite(d=echo), expected={"r": echo})
        params = await exchange(client, MCUMgrParametersRead())
        transport.initialize(params.buf_size)
        print(f"buf_size={params.buf_size}, buf_count={params.buf_count}, "
              f"client limit={transport.max_unencoded_size}")
        count = (await exchange(client, CountSupportedGroups())).count
        assert 0 < count <= 256
        groups = [int((await exchange(client, GroupId(index=i))).group)
                  for i in range(count)]
        assert len(set(groups)) == count
        print("groups:", groups)
        meta = await exchange(client, request(65, 2, {"group": 65},
                                              (("name", str), ("major", int), ("minor", int))))
        assert (meta.name, meta.major) == ("org.pinbridge.metadata", 2)
        dev = await exchange(client, request(65, 0, {}, (("arch", str), ("lib", str))))
        app = await exchange(client, request(65, 1, {}, (("app", str), ("appver", str))))
        print(f"architecture={dev.arch}, lib={dev.lib}, app={app.app}, appver={app.appver}")
        if discover:
            # Establishing a session replaces the existing logical token,
            # but discovery executes no resource/method callbacks.
            sid = secrets.token_bytes(8)
            await establish(client, sid)
            for group, contract, major, descriptor_fields in (
                (64, "org.pinbridge.gpio", 2, (("name", str), ("caps", int))),
                (66, "org.pinbridge.methods", 1, (("name", str), ("ops", int))),
            ):
                if group not in groups:
                    continue
                info = await exchange(client, request(65, 2, {"group": group},
                                                      (("name", str), ("major", int), ("minor", int))))
                assert (info.name, info.major) == (contract, major)
                quantity = await exchange(client, request(group, 0, {"sid": sid},
                                                           (("sid", bytes), ("count", int))))
                assert quantity.sid == sid and 0 < quantity.count <= 255
                for i in range(quantity.count):
                    desc = await exchange(client, request(group, 1, {"sid": sid, "index": i},
                                                           (("sid", bytes), *descriptor_fields)))
                    assert desc.sid == sid
                    print(contract, i, desc.name, getattr(desc, descriptor_fields[1][0]))
        print("PASS: serial echo, parameters, enumeration and metadata"
              + (" and resource/method discovery" if discover else ""))
    finally:
        await client.disconnect()


async def main():
    print(f"smpclient={version('smpclient')}, smp={version('smp')}, "
          f"cbor2={version('cbor2')}, pyserial={version('pyserial')}")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", nargs="?", help="compiled native fixture executable")
    parser.add_argument("--port", help="physical serial device (e.g. COM3 or /dev/ttyUSB0)")
    parser.add_argument("--firmware-version", help="expected library version for the native fixture")
    parser.add_argument("--boot-delay", type=float, default=2.0)
    parser.add_argument("--discover", action="store_true",
                        help="establish a fresh session and discover resources/methods")
    args = parser.parse_args()
    if bool(args.server) == bool(args.port) or args.boot_delay < 0:
        parser.error("Specify exactly one of server or --port, with a nonnegative boot delay")
    if args.server and not args.firmware_version:
        parser.error("--firmware-version is required with the native fixture")
    if args.port and args.firmware_version is not None:
        parser.error("--firmware-version applies only to the native fixture")
    if args.port:
        await smoke(args.port, args.boot_delay, args.discover)
    else:
        await basic(args.server, args.firmware_version)
        await boundaries(args.server)
        print(f"PASS: {transactions} verified SMP regression transactions")
        # Also exercise the opt-in hardware smoke path against the fixture.
        before = transactions
        with endpoint(args.server) as port:
            await smoke(port, 0, True)
        print(f"PASS: {transactions - before} additional smoke transactions on the PTY fixture")


if __name__ == "__main__":
    asyncio.run(main())
