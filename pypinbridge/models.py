"""Immutable discovery records and protocol symbols."""

from dataclasses import dataclass
from enum import Enum, IntEnum, IntFlag


class Mode(IntEnum):
    INPUT = 0
    INPUT_PULLUP = 1
    OUTPUT = 2


class Capability(IntFlag):
    READ = 1
    WRITE = 2
    ANALOG = 4
    PWM = 8
    MODE_INPUT = 16
    MODE_INPUT_PULLUP = 32
    MODE_OUTPUT = 64
    RELEASE = 128


class MethodOperation(IntEnum):
    READ = 1
    WRITE = 2


class ConnectionState(Enum):
    CLOSED = "closed"
    CONNECTING = "connecting"
    DISCOVERING = "discovering"
    READY = "ready"
    NEEDS_RESYNC = "needs_resync"


@dataclass(frozen=True)
class DeviceInfo:
    arch: str
    lib: str


@dataclass(frozen=True)
class ApplicationInfo:
    app: str
    appver: str


@dataclass(frozen=True)
class ServiceInfo:
    group: int
    name: str | None = None
    major: int | None = None
    minor: int | None = None


@dataclass(frozen=True)
class ResourceInfo:
    name: str
    caps: Capability


@dataclass(frozen=True)
class MethodInfo:
    name: str
    ops: MethodOperation


@dataclass(frozen=True)
class PacketCapacity:
    buf_size: int
    buf_count: int
    request_limit: int
    response_limit: int
