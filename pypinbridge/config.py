"""Explicit connection settings and application-specific Pi resource mapping."""

from collections.abc import Mapping
from dataclasses import dataclass
import math
import os
from pathlib import Path
import tomllib
from types import MappingProxyType

from ._codec import name_arg
from .errors import ConfigurationError


@dataclass(frozen=True)
class MappingEntry:
    """Describe the mapping from a BCM channel to one registered resource.

    Args:
        name: Case-sensitive resource name registered by the sketch.
        kind: "fixed-input", "fixed-output" or "configurable".
        cleanup: "local-only" to remove only the binding, or "release"
            to invoke the sketch's RELEASE callback.
        pull: Required for fixed-input ("off" or "up"); otherwise None.

    Immutable; invalid fields raise ConfigurationError.
    """

    name: str
    kind: str
    cleanup: str
    pull: str | None = None

    def __post_init__(self):
        name_arg(self.name)
        if self.kind not in ("fixed-input", "fixed-output", "configurable"):
            raise ConfigurationError("Mapping kind must be fixed-input, fixed-output or configurable")
        if self.cleanup not in ("local-only", "release"):
            raise ConfigurationError("Mapping cleanup must be local-only or release")
        if self.kind == "fixed-input":
            if self.pull not in ("off", "up"):
                raise ConfigurationError("Fixed input mapping requires explicit pull=off or up")
        elif self.pull is not None:
            raise ConfigurationError("Only a fixed input mapping specifies a fixed pull")


@dataclass(frozen=True)
class ConnectionSettings:
    """Hold immutable serial connection settings and host discovery limits.

    port is required; baudrate must be a positive integer (default
    115200). request_timeout, startup_timeout and discovery_timeout are
    positive finite seconds; boot_delay is nonnegative and smaller than
    startup_timeout. Defaults are 0.5, 5, 10 and 2 seconds respectively.

    max_packet_size is 64-65533 bytes (default 4096); max_groups is
    3-65535 (default 256); max_resources and max_methods are 1-255
    (default 255). Limits are host bounds, not controller guarantees.
    Invalid settings raise ConfigurationError.
    """

    port: str
    baudrate: int = 115200
    request_timeout: float = 0.5
    startup_timeout: float = 5.0
    discovery_timeout: float = 10.0
    boot_delay: float = 2.0
    max_packet_size: int = 4096
    max_groups: int = 256
    max_resources: int = 255
    max_methods: int = 255

    def __post_init__(self):
        if not isinstance(self.port, str) or not self.port.strip():
            raise ConfigurationError("Specify a serial port or set PYPINBRIDGE_CONFIG")
        if type(self.baudrate) is not int or self.baudrate <= 0:
            raise ConfigurationError("baudrate must be a positive integer")
        for attr in ("request_timeout", "startup_timeout", "discovery_timeout", "boot_delay"):
            value = getattr(self, attr)
            if type(value) not in (int, float) or not math.isfinite(value) or (
                    value < 0 if attr == "boot_delay" else value <= 0):
                raise ConfigurationError(f"Invalid {attr}")
        if self.boot_delay >= self.startup_timeout:
            raise ConfigurationError("boot_delay must be smaller than startup_timeout")
        for attr, low, high in (("max_packet_size", 64, 65533), ("max_groups", 3, 65535),
                                ("max_resources", 1, 255), ("max_methods", 1, 255)):
            value = getattr(self, attr)
            if type(value) is not int or not low <= value <= high:
                raise ConfigurationError(f"{attr} must be in {low}..{high}")


def parse_mapping(entries):
    """Validate BCM channel mappings and return an immutable mapping.

    Accept integer channels 0-27 (or decimal string keys), with unique
    resource names and MappingEntry or equivalent mapping values.
    None returns an empty mapping. Raises ConfigurationError for
    invalid entries.
    """
    if entries is None:
        return MappingProxyType({})
    if not isinstance(entries, Mapping):
        raise ConfigurationError("Expected a BCM-to-resource mapping")
    result = {}
    names = set()
    for channel, entry in entries.items():
        if type(channel) is str and channel.isascii() and channel.isdecimal():
            channel = int(channel)
        if type(channel) is not int or not 0 <= channel <= 27 or channel in result:
            raise ConfigurationError("Invalid or duplicate BCM mapping channel")
        if isinstance(entry, Mapping):
            try:
                entry = MappingEntry(**entry)
            except TypeError:
                raise ConfigurationError("Invalid mapping entry fields") from None
        if not isinstance(entry, MappingEntry) or entry.name in names:
            raise ConfigurationError("Mapping entries must use unique resource names")
        result[channel] = entry
        names.add(entry.name)
    return MappingProxyType(result)


def _table(config, key):
    value = config.get(key, {})
    if not isinstance(value, dict):
        raise ConfigurationError(f"Expected TOML table [{key}]")
    return value


def load_settings(config, overrides, expected_app, expected_appver, mapping):
    """Resolve explicit settings, selected TOML configuration and defaults.

    Return (ConnectionSettings, app, appver, read-only BCM mapping).
    Non-None overrides take precedence over file values. A mapping
    requires both application identity and version. Invalid configuration
    raises ConfigurationError.
    """
    path = config if config is not None else os.environ.get("PYPINBRIDGE_CONFIG")
    contents = {}
    if path:
        try:
            with Path(path).open("rb") as stream:
                contents = tomllib.load(stream)
        except (OSError, ValueError, TypeError) as exc:
            raise ConfigurationError("Could not read PinBridge TOML configuration") from None
    if set(contents) - {"connection", "device", "gpio"}:
        raise ConfigurationError("Unknown PinBridge configuration table")
    settings = dict(_table(contents, "connection"))
    settings.update({k: v for k, v in overrides.items() if v is not None})
    try:
        settings = ConnectionSettings(**settings)
    except TypeError:
        raise ConfigurationError("Missing port or invalid connection setting") from None

    device = _table(contents, "device")
    gpio = _table(contents, "gpio")
    if set(device) - {"app", "appver"} or set(gpio) - {"bcm_to_resource"}:
        raise ConfigurationError("Unknown device or GPIO setting")
    app = expected_app if expected_app is not None else device.get("app")
    appver = expected_appver if expected_appver is not None else device.get("appver")
    validate_application(app, appver)
    entries = parse_mapping(mapping if mapping is not None else gpio.get("bcm_to_resource"))
    if entries and app is None:
        raise ConfigurationError("A GPIO mapping requires an expected app and appver")
    return settings, app, appver, entries


def validate_application(app, appver):
    """Require either two nonempty identity/version strings or two None values.

    Raises ConfigurationError if only one is provided or either is invalid.
    """
    if app is None and appver is None:
        return
    if (not isinstance(app, str) or not app or not isinstance(appver, str) or not appver):
        raise ConfigurationError("Specify both expected_app and expected_appver")


BOARD_TO_BCM = MappingProxyType({
    3: 2, 5: 3, 7: 4, 8: 14, 10: 15, 11: 17, 12: 18, 13: 27,
    15: 22, 16: 23, 18: 24, 19: 10, 21: 9, 22: 25, 23: 11, 24: 8,
    26: 7, 27: 0, 28: 1, 29: 5, 31: 6, 32: 12, 33: 13, 35: 19,
    36: 16, 37: 26, 38: 20, 40: 21,
})
