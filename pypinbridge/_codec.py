"""PinBridge map-profile validation around the standard cbor2 codec."""

from collections.abc import Mapping
from io import BytesIO
import re

import cbor2

from .errors import ConfigurationError, ProtocolError


_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,23}", re.ASCII)


def valid_name(value):
    return isinstance(value, str) and _NAME.fullmatch(value) is not None


def name_arg(value):
    if not valid_name(value):
        raise ConfigurationError("Expected a registered resource/method name (1–24 ASCII characters)")
    return value


def uint_arg(value, limit, label):
    if type(value) is not int or not 0 <= value <= limit:
        raise ConfigurationError(f"{label} must be an integer in 0..{limit}")
    return value


def digital_arg(value):
    if type(value) is bool:
        return int(value)
    return uint_arg(value, 1, "Digital value")


def _scalar(value):
    if type(value) is int:
        return -(1 << 63) <= value < (1 << 64)
    if type(value) is str:
        try:
            value.encode("utf-8")
        except UnicodeError:
            return False
        return True
    return type(value) in (bytes, bool)


def _key(value):
    return type(value) is str and 1 <= len(value) <= 24 and all(33 <= ord(c) <= 126 for c in value)


def arguments(values, reserved, limit):
    if values is None:
        return {}
    if not isinstance(values, Mapping) or len(values) > limit:
        raise ConfigurationError(f"Expected a flat map of at most {limit} argument fields")
    result = dict(values)
    for key, value in result.items():
        if not _key(key) or key in reserved or not _scalar(value):
            raise ConfigurationError("Invalid or reserved application argument field/type")
    return result


def flat_result(values, reserved=(), limit=15):
    if len(values) > limit or any(not _key(k) or k in reserved or not _scalar(v)
                                 for k, v in values.items()):
        raise ProtocolError("Invalid flat application result map")
    return values


def field(values, key, typ, *, minimum=None, maximum=None):
    value = values.get(key)
    if type(value) is not typ or (minimum is not None and value < minimum) or (
            maximum is not None and value > maximum):
        raise ProtocolError(f"Invalid response field: {key}")
    return value


def _check_wire_profile(data):
    """Check encoded structure, not values; decoding is exclusively cbor2.

    Reject tags (including tags cbor2 would interpret as plain integers),
    indefinite strings, unsupported simple values, excessive container counts
    and trailing items before any general-purpose CBOR decoding.
    """
    pos = 0

    def take(n):
        nonlocal pos
        if n > len(data) - pos:
            raise ProtocolError("Truncated CBOR payload")
        part = data[pos:pos + n]
        pos += n
        return part

    def item(depth):
        nonlocal pos
        if depth > 3:
            raise ProtocolError("Excessive CBOR nesting")
        first = take(1)[0]
        major, additional = first >> 5, first & 31
        if major == 6 or (major == 7 and additional not in (20, 21)):
            raise ProtocolError("Unsupported CBOR tag or simple value")
        if additional < 24:
            length = additional
        elif additional <= 27:
            length = int.from_bytes(take(1 << (additional - 24)), "big")
        elif additional == 31 and major == 5:
            if depth != 0:
                raise ProtocolError("Unexpected indefinite nested CBOR map")
            count = 0
            while pos < len(data) and data[pos] != 255:
                count += 1
                if count > 16:
                    raise ProtocolError("Too many CBOR map fields")
                item(depth + 1)
                item(depth + 1)
            if take(1) != b"\xff":
                raise ProtocolError("Unterminated CBOR map")
            return
        else:
            raise ProtocolError("Unsupported CBOR item encoding")
        if major in (2, 3):
            take(length)
        elif major in (4, 5):
            if length > (16 if major == 5 else 256):
                raise ProtocolError("Too many CBOR container items")
            for _ in range(length * (2 if major == 5 else 1)):
                item(depth + 1)

    if not data or data[0] >> 5 != 5:
        raise ProtocolError("Expected one CBOR map")
    item(0)
    if pos != len(data):
        raise ProtocolError("Trailing CBOR data")


def decode_map(data):
    _check_wire_profile(data)
    try:
        values = cbor2.CBORDecoder(BytesIO(data), max_depth=4,
                                   allow_duplicate_keys=False,
                                   strict_hashable_types=True).decode()
    except Exception:
        raise ProtocolError("Malformed CBOR map") from None
    if type(values) is not dict or any(not _key(key) for key in values):
        raise ProtocolError("Invalid CBOR map keys")
    return values
