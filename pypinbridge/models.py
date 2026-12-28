"""Immutable discovery records and protocol symbols."""

from dataclasses import dataclass
from enum import Enum, IntEnum, IntFlag


class Mode(IntEnum):
    """Wire mode values for configuring an input, pulled-up input or output."""

    INPUT = 0
    INPUT_PULLUP = 1
    OUTPUT = 2


class Capability(IntFlag):
    """Bit flags advertising the supported operations of a registered resource."""

    READ = 1
    WRITE = 2
    ANALOG = 4
    PWM = 8
    MODE_INPUT = 16
    MODE_INPUT_PULLUP = 32
    MODE_OUTPUT = 64
    RELEASE = 128


class MethodOperation(IntEnum):
    """The SMP operation (READ or WRITE) declared for a registered named method."""

    READ = 1
    WRITE = 2


class ConnectionState(Enum):
    """Local lifecycle state of a PinBridge connection.

    NEEDS_RESYNC requires explicit recovery; only READY permits ordinary
    application operations.
    """

    CLOSED = "closed"
    CONNECTING = "connecting"
    DISCOVERING = "discovering"
    READY = "ready"
    NEEDS_RESYNC = "needs_resync"


@dataclass(frozen=True)
class DeviceInfo:
    """Immutable controller architecture (arch) and firmware library version (lib)."""

    arch: str
    lib: str


@dataclass(frozen=True)
class ApplicationInfo:
    """Immutable registered sketch identity (app) and sketch version (appver)."""

    app: str
    appver: str


@dataclass(frozen=True)
class ServiceInfo:
    """Immutable SMP group ID and optional contract name and version.

    Standard groups may not provide metadata; name, major and minor
    are then None.
    """

    group: int
    name: str | None = None
    major: int | None = None
    minor: int | None = None


@dataclass(frozen=True)
class ResourceInfo:
    """Immutable registered resource name and supported Capability flags (caps)."""

    name: str
    caps: Capability


@dataclass(frozen=True)
class MethodInfo:
    """Immutable registered method name and declared MethodOperation (ops)."""

    name: str
    ops: MethodOperation


@dataclass(frozen=True)
class PacketCapacity:
    """Immutable controller buffer metadata and effective SMP packet limits.

    buf_size and buf_count are advertised by the controller;
    request_limit and response_limit are effective byte limits,
    including the SMP header.
    """

    buf_size: int
    buf_count: int
    request_limit: int
    response_limit: int
