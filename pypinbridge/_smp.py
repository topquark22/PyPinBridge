"""Synchronous adapter over smpclient; no independent SMP transport/codec."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import os
from typing import Any, ClassVar

from pydantic import Field, create_model
from serial import SerialException
from smp import header, message
from smpclient import SMPClient
from smpclient.transport import SMPTransportDisconnected
from smpclient.transport.serial import Auto, SMPSerialTransport

from ._codec import decode_map, field, flat_result
from .errors import (ConfigurationError, ConnectionError, ManagementError,
                     ProtocolError, RequestContext, RequestTimeoutError,
                     ServiceError, SessionLostError)
from .models import PacketCapacity


@lru_cache(maxsize=128)
def _request_type(group, command, write, keys):
    request_base = message.WriteRequest if write else message.ReadRequest
    response_base = message.WriteResponse if write else message.ReadResponse

    # SMPClient.request handles transport and sequence correlation. Its normal
    # model decoding coerces some values and discards duplicate CBOR keys.
    # Capture the raw response via its model interface instead, then validate
    # both successes and error envelopes using the PinBridge profile.
    def loads(cls, data):
        return cls(header=header.Header.loads(data[:header.Header.SIZE]), smp_data=data)

    response = type("RawResponse", (response_base,), {
        "__module__": __name__,
        "_GROUP_ID": group,
        "_COMMAND_ID": command,
        "loads": classmethod(loads),
    })

    def redacted(self):
        return f"SMP {group}:{command} sequence={self.sequence}"

    request = type("PinBridgeRequest", (request_base,), {
        "__module__": __name__,
        "__annotations__": {"_Response": ClassVar[type], "_ErrorV1": ClassVar[type],
                            "_ErrorV2": ClassVar[type]},
        "_GROUP_ID": group,
        "_COMMAND_ID": command,
        "_Response": response,
        "_ErrorV1": response,
        "_ErrorV2": response,
        "__str__": redacted,
        "__repr__": redacted,
    })
    # Use serialization aliases so application fields called header, version,
    # sequence, model_config, etc. remain valid ordinary CBOR map keys.
    return create_model(
        "PinBridgeCommand", __base__=request,
        **{f"arg{i}": (Any, Field(serialization_alias=key)) for i, key in enumerate(keys)},
    )


def _request(group, command, write, payload, sequence):
    model = _request_type(group, command, write, tuple(payload))
    return model(sequence=sequence, **{f"arg{i}": value for i, value in enumerate(payload.values())})


class _Runtime:
    """Keep all async operations on one worker/event loop, even across callers."""

    def __init__(self):
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="PinBridge")
        self._runner = None

    def run(self, coroutine):
        def run():
            if self._runner is None:
                self._runner = asyncio.Runner()
            return self._runner.run(coroutine)

        future = self._worker.submit(run)
        try:
            return future.result()
        except KeyboardInterrupt:
            # Do not let another caller start a transaction while an interrupted
            # synchronous caller's bounded operation is still in flight.
            try:
                future.result()
            except Exception:
                pass
            raise

    def close(self):
        if self._runner is not None:
            try:
                self._worker.submit(self._runner.close).result()
            finally:
                self._worker.shutdown(wait=True)
        else:
            self._worker.shutdown(wait=True)


def serial_transport(settings):
    return SMPSerialTransport(Auto(), baudrate=settings.baudrate, bytesize=8,
                              parity="N", stopbits=1, timeout=0,
                              xonxoff=False, rtscts=False, dsrdtr=False,
                              write_timeout=settings.request_timeout,
                              exclusive=True if os.name == "posix" else None)


class Engine:
    def __init__(self, settings, transport_factory):
        self.settings = settings
        self.transport_factory = transport_factory
        self.transport = None
        self.client = None
        self.runtime = None
        self.capacity = None
        self.sequence = 0
        self.last_context = None

    def open(self, timeout):
        self.runtime = _Runtime()
        try:
            self.transport = self.transport_factory(self.settings)
            self.client = SMPClient(self.transport, self.settings.port,
                                    timeout_s=self.settings.request_timeout)

            async def connect():
                async with asyncio.timeout(timeout):
                    await self.transport.connect(self.settings.port, timeout)

            self.runtime.run(connect())
        except TimeoutError:
            try:
                self.close()
            except Exception:
                pass
            raise RequestTimeoutError("Timed out opening PinBridge serial port") from None
        except Exception:
            try:
                self.close()
            except Exception:
                pass
            raise ConnectionError("Could not open PinBridge serial port") from None

    def close(self):
        runtime, client = self.runtime, self.client
        self.runtime = self.client = self.transport = self.capacity = None
        if runtime is not None:
            try:
                if client is not None:
                    runtime.run(client.disconnect())
            finally:
                runtime.close()

    def negotiate(self, size, count):
        if not 32 <= size <= 65533 or not 1 <= count <= 65535:
            raise ProtocolError("Invalid server communication parameters")
        bound = min(size, self.settings.max_packet_size)
        try:
            self.transport.initialize(bound)
            limit = min(bound, self.transport.max_unencoded_size)
        except Exception:
            raise ProtocolError("Invalid transport capacity") from None
        if limit < 28:
            raise ProtocolError("Server packet capacity too small")
        self.capacity = PacketCapacity(size, count, limit, bound)

    def exchange(self, group, command, write, payload, timeout, *, resource=None, method=None):
        seq = self.sequence
        context = RequestContext(group, command, "write" if write else "read", seq,
                                 resource, method)
        self.last_context = context
        limit = (self.capacity.request_limit if self.capacity else
                 min(self.settings.max_packet_size, self.transport.max_unencoded_size))
        # Bound the work before constructing a Pydantic model/CBOR packet.
        if any(isinstance(value, (str, bytes)) and len(value) > limit
               for value in payload.values()):
            raise ConfigurationError(f"Request field exceeds the {limit}-byte packet limit",
                                     context=context)
        try:
            request = _request(group, command, write, payload, seq)
        except Exception:
            raise ConfigurationError("Could not encode PinBridge request", context=context) from None
        if len(request.BYTES) > limit:
            raise ConfigurationError(f"Request packet is {len(request.BYTES)} bytes; limit is {limit}",
                                     context=context)
        self.sequence = (seq + 1) & 255
        try:
            reply = self.runtime.run(self.client.request(request, timeout_s=timeout))
        except TimeoutError:
            raise RequestTimeoutError("PinBridge request timed out", context=context,
                                      outcome_unknown=True) from None
        except (SMPTransportDisconnected, SerialException, OSError):
            raise ConnectionError("PinBridge serial communication failed", context=context,
                                  outcome_unknown=True) from None
        except Exception:
            raise ProtocolError("SMP response or transport validation failed", context=context,
                                outcome_unknown=True) from None

        try:
            raw = reply.BYTES
            response_limit = (self.capacity.response_limit if self.capacity
                              else self.settings.max_packet_size)
            if (not 8 <= len(raw) <= response_limit
                    or raw[0] != (0x0b if write else 0x09) or raw[1] != 0
                    or reply.header.sequence != seq or reply.header.group_id != group
                    or reply.header.command_id != command
                    or reply.header.length != len(raw) - 8):
                raise ProtocolError("Unexpected SMP response envelope")
            values = decode_map(raw[8:])
            if "rc" in values:
                if set(values) != {"rc"}:
                    raise ProtocolError("Ambiguous SMP management error")
                raise ManagementError(field(values, "rc", int, minimum=1, maximum=65535),
                                      context=context)
            if "err" in values:
                if set(values) != {"err"} or type(values["err"]) is not dict or set(
                        values["err"]) != {"group", "rc"}:
                    raise ProtocolError("Malformed SMP service error")
                err = values["err"]
                reported = field(err, "group", int, minimum=0, maximum=65535)
                code = field(err, "rc", int, minimum=1, maximum=65535)
                cls = SessionLostError if (reported, code) == (65, 1) else ServiceError
                raise cls(reported, code, context=context)
            return flat_result(values, limit=16)
        except ProtocolError as exc:
            exc.context = context
            exc.outcome_unknown = True
            raise
