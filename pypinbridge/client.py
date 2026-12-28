"""Public synchronous PinBridge connection and shared discovery/session state."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from contextlib import contextmanager
from dataclasses import replace
from threading import RLock
from time import monotonic, sleep
from types import MappingProxyType
import secrets

from ._codec import field, flat_result, name_arg, uint_arg, valid_name
from ._smp import Engine, serial_transport
from .config import load_settings, validate_application
from .errors import (ConfigurationError, ConnectionError, PinBridgeError,
                     ProtocolError, RequestTimeoutError, SessionLostError,
                     UnsupportedOperationError)
from .models import (ApplicationInfo, Capability, ConnectionState, DeviceInfo,
                     MethodInfo, MethodOperation, PacketCapacity, ResourceInfo, ServiceInfo)

if TYPE_CHECKING:
    from .arduino import Arduino
    from .native_gpio import NativeGPIO
    from .rpc import RPCProxy
    from .services import Service


class PinBridge:
    """Manage one controller connection and its logical session.

    Construction validates configuration without opening I/O. Operations
    are synchronous and serialized. Discovered metadata and application
    operations require a READY connection. Local validation errors raise
    ConfigurationError; missing services, resources or capabilities raise
    UnsupportedOperationError. Remote and communication failures raise
    PinBridgeError subclasses. A communication or protocol fault may
    require explicit reconnect; ordinary requests are never replayed.
    """

    def __init__(self, port=None, *, config=None, baudrate=None,
                 request_timeout=None, startup_timeout=None, discovery_timeout=None,
                 boot_delay=None, max_packet_size=None, max_groups=None,
                 max_resources=None, max_methods=None, expected_app=None,
                 expected_appver=None, mapping=None, discover_gpio=True,
                 discover_methods=True, transport_factory=None):
        """Construct a client without opening the serial port.

        Args:
            port: Serial port name, such as COM3 or /dev/ttyUSB0.
            config: TOML file path; otherwise use PYPINBRIDGE_CONFIG if set.
            baudrate: Serial baud rate (default 115200).
            request_timeout: Per-transaction timeout in seconds (default 0.5).
            startup_timeout: Total startup budget in seconds (default 5).
            discovery_timeout: Discovery budget in seconds (default 10).
            boot_delay: Wait after opening serial, in seconds (default 2).
            max_packet_size: Host packet limit in bytes (default 4096).
            max_groups: Group discovery limit (default 256).
            max_resources: GPIO discovery limit (default 255).
            max_methods: Method discovery limit (default 255).
            expected_app: Expected sketch identity, paired with expected_appver.
            expected_appver: Exact expected sketch version.
            mapping: BCM channel to MappingEntry (or equivalent dict) mapping.
                Requires an expected application and version.
            discover_gpio: Discover GPIO resources during connect (default True).
                A mapping always requires discovery.
            discover_methods: Discover named methods during connect (default True).
            transport_factory: Optional callable accepting ConnectionSettings
                and returning an SMP transport, for advanced use or testing.

        Explicit non-None settings override TOML values, then defaults.
        A port is required; an explicit mapping replaces the file mapping.
        Raises ConfigurationError for invalid or missing configuration.
        """
        overrides = dict(port=port, baudrate=baudrate, request_timeout=request_timeout,
                         startup_timeout=startup_timeout, discovery_timeout=discovery_timeout,
                         boot_delay=boot_delay, max_packet_size=max_packet_size,
                         max_groups=max_groups, max_resources=max_resources,
                         max_methods=max_methods)
        self._settings, self._expected_app, self._expected_appver, self._mapping = load_settings(
            config, overrides, expected_app, expected_appver, mapping)
        if type(discover_gpio) is not bool or type(discover_methods) is not bool:
            raise ConfigurationError("Discovery options must be booleans")
        if transport_factory is not None and not callable(transport_factory):
            raise ConfigurationError("transport_factory must be callable")
        self._factory = transport_factory or serial_transport
        self._discover_gpio = discover_gpio
        self._discover_methods = discover_methods
        self._lock = RLock()
        self._state = ConnectionState.CLOSED
        self._generation = 0
        self._engine = None
        self._deadline = None
        self._clear_session()

    def _clear_session(self):
        self._sid = None
        self._device = self._application = None
        self._services = {}
        self._resources = self._methods = None
        self._versions = {}

    @property
    def state(self) -> ConnectionState:
        """Return the current ConnectionState, even when disconnected."""
        with self._lock:
            return self._state

    @property
    def settings(self):
        """Return the immutable ConnectionSettings used for the connection."""
        return self._settings

    @property
    def mapping(self):
        """Return the read-only mapping from BCM channels to MappingEntry records."""
        return self._mapping

    @property
    def generation(self) -> int:
        """Return the local session generation counter.

        It increases after each successful new connection. Handles obtained
        during an earlier generation are invalid after reconnect.
        """
        with self._lock:
            return self._generation

    def _ready(self, generation=None):
        if self._state is not ConnectionState.READY:
            raise ConnectionError(f"PinBridge is {self._state.value}; connect or explicitly reconnect")
        if generation is not None and generation != self._generation:
            raise ConnectionError("Stale PinBridge service handle; obtain a new handle")

    @contextmanager
    def _operation(self, generation=None):
        with self._lock:
            self._ready(generation)
            try:
                yield
            except (ProtocolError, ConnectionError, SessionLostError, KeyboardInterrupt) as exc:
                if isinstance(exc, PinBridgeError) and exc.context is None and self._engine:
                    exc.context = self._engine.last_context
                    exc.outcome_unknown = True
                self._state = ConnectionState.NEEDS_RESYNC
                self._clear_session()
                raise

    @property
    def device_info(self) -> DeviceInfo:
        """Return the discovered architecture and firmware library version (DeviceInfo)."""
        with self._lock:
            self._ready()
            return self._device

    @property
    def application_info(self) -> ApplicationInfo:
        """Return the discovered ApplicationInfo (sketch identity and version)."""
        with self._lock:
            self._ready()
            return self._application

    @property
    def capacity(self) -> PacketCapacity:
        """Return the negotiated PacketCapacity, including effective packet limits."""
        with self._lock:
            self._ready()
            return self._engine.capacity

    def services(self) -> Mapping[int, ServiceInfo]:
        """Return a read-only mapping of SMP group IDs to ServiceInfo records.

        Includes standard SMP groups, built-in PinBridge services and
        registered custom groups. Does not invoke application callbacks.
        """
        with self._lock:
            self._ready()
            return MappingProxyType(dict(self._services))

    def _timeout(self):
        limit = self._settings.request_timeout
        if self._deadline is not None:
            remaining = self._deadline - monotonic()
            if remaining <= 0:
                raise RequestTimeoutError("PinBridge lifecycle deadline expired")
            limit = min(limit, remaining)
        return limit

    def _exchange(self, group, command, payload=None, *, write=False, resource=None, method=None):
        return self._engine.exchange(group, command, write, payload or {}, self._timeout(),
                                     resource=resource, method=method)

    def _stateful(self, group, command, payload=None, *, write=False, resource=None, method=None):
        values = self._exchange(group, command, {"sid": self._sid, **(payload or {})},
                                write=write, resource=resource, method=method)
        if field(values, "sid", bytes) != self._sid:
            raise ProtocolError("Incorrect PinBridge session token")
        del values["sid"]
        return values

    def _metadata(self, group):
        values = self._exchange(65, 2, {"group": group})
        name = field(values, "name", str)
        if not name or len(name.encode("utf-8")) > 64:
            raise ProtocolError("Invalid service contract name")
        return ServiceInfo(group, name, field(values, "major", int, minimum=0, maximum=65535),
                           field(values, "minor", int, minimum=0, maximum=65535))

    def _require_contract(self, group, name, major):
        info = self._services.get(group)
        if info is None:
            raise UnsupportedOperationError(f"Service {name} is not registered")
        if (info.name, info.major) != (name, major):
            raise UnsupportedOperationError(f"Incompatible service contract: {name} v{major}")
        return info

    def _check_expected(self, *, required=False):
        if self._expected_app is None:
            if required:
                raise ConfigurationError("Named method calls require expected_app and expected_appver")
        elif (self._application.app, self._application.appver) != (
                self._expected_app, self._expected_appver):
            raise ConfigurationError("Connected sketch does not match the expected application/version")

    def expect_application(self, app, appver):
        """Confirm the exact sketch contract before invoking named methods.

        Args:
            app: Expected application identity (nonempty string).
            appver: Expected application version (nonempty string).

        Raises ConfigurationError if metadata does not match or if this
        would change the contract associated with a configured GPIO mapping.
        """
        validate_application(app, appver)
        if app is None:
            raise ConfigurationError("Specify an application and version")
        with self._lock:
            self._ready()
            if self._mapping and (app, appver) != (self._expected_app, self._expected_appver):
                raise ConfigurationError("Cannot change the contract of a configured GPIO mapping")
            if (app, appver) != (self._application.app, self._application.appver):
                raise ConfigurationError("Connected sketch does not match the expected application/version")
            self._expected_app, self._expected_appver = app, appver

    def _sync(self):
        # Echo is the only retried command. Every retry carries a fresh value.
        while True:
            echo = secrets.token_hex(8)
            try:
                result = self._exchange(0, 0, {"d": echo}, write=True)
                if field(result, "r", str) != echo:
                    raise ProtocolError("Incorrect startup echo")
                return
            except (RequestTimeoutError, ProtocolError):
                if monotonic() >= self._deadline:
                    raise
                sleep(min(0.05, max(0, self._deadline - monotonic())))

    def connect(self) -> PinBridge:
        """Open the transport, synchronize, discover and establish a session.

        Return this client. Calling connect while READY is a no-op.
        Opening serial may reset the board. Discovery validates the expected
        application and mapping, and does not invoke application callbacks.
        On startup or discovery failure, the connection is closed and the
        error propagated. Use close or reconnect before opening again from
        NEEDS_RESYNC.
        """
        with self._lock:
            if self._state is ConnectionState.READY:
                return self
            if self._state is not ConnectionState.CLOSED:
                raise ConnectionError("Close or explicitly reconnect before opening again")
            self._state = ConnectionState.CONNECTING
            self._engine = Engine(self._settings, self._factory)
            self._deadline = monotonic() + self._settings.startup_timeout
            try:
                self._engine.open(self._settings.startup_timeout)
                if self._deadline - monotonic() <= self._settings.boot_delay:
                    raise RequestTimeoutError("Startup deadline expired before bootloader delay")
                sleep(self._settings.boot_delay)
                self._sync()
                params = self._exchange(0, 6)
                self._engine.negotiate(field(params, "buf_size", int, minimum=1, maximum=65533),
                                       field(params, "buf_count", int, minimum=1, maximum=65535))
                self._state = ConnectionState.DISCOVERING
                self._deadline = monotonic() + self._settings.discovery_timeout
                count = field(self._exchange(10, 0), "count", int,
                              minimum=3, maximum=self._settings.max_groups)
                groups = set()
                for index in range(count):
                    result = self._exchange(10, 2, {"index": index})
                    group = field(result, "group", int, minimum=0, maximum=65535)
                    if group in groups or ("end" in result and (
                            field(result, "end", bool) != (index == count - 1))):
                        raise ProtocolError("Inconsistent SMP group enumeration")
                    groups.add(group)
                if not {0, 10, 65} <= groups:
                    raise ProtocolError("Required SMP groups are absent")
                self._services = {group: ServiceInfo(group) for group in sorted(groups)}
                self._services[65] = self._metadata(65)
                self._require_contract(65, "org.pinbridge.metadata", 2)
                device = self._exchange(65, 0)
                app = self._exchange(65, 1)
                self._device = DeviceInfo(field(device, "arch", str), field(device, "lib", str))
                self._application = ApplicationInfo(field(app, "app", str), field(app, "appver", str))
                if not all((self._device.arch, self._device.lib, self._application.app,
                            self._application.appver)):
                    raise ProtocolError("Empty device or application identity")
                self._check_expected()
                for group in sorted(groups - {0, 10, 65}):
                    if group in (64, 66) or group >= 256:
                        self._services[group] = self._metadata(group)
                if (64 in groups and self._discover_gpio) or self._mapping:
                    self._require_contract(64, "org.pinbridge.gpio", 2)
                if 66 in groups and self._discover_methods:
                    self._require_contract(66, "org.pinbridge.methods", 1)
                self._sid = secrets.token_bytes(8)
                reply = self._exchange(65, 3, {"sid": self._sid}, write=True)
                if field(reply, "sid", bytes) != self._sid:
                    raise ProtocolError("Session establishment returned the wrong token")
                if (64 in groups and self._discover_gpio) or self._mapping:
                    self._catalogue(64)
                if 66 in groups and self._discover_methods:
                    self._catalogue(66)
                self._validate_mapping()
                self._generation += 1
                self._state = ConnectionState.READY
                return self
            except BaseException as exc:
                if isinstance(exc, ProtocolError) and exc.context is None:
                    exc.context = self._engine.last_context
                    exc.outcome_unknown = True
                try:
                    self.close()
                except PinBridgeError:
                    pass
                raise
            finally:
                self._deadline = None

    def _catalogue(self, group, refresh=False):
        gpio = group == 64
        self._require_contract(group, "org.pinbridge.gpio" if gpio else "org.pinbridge.methods",
                               2 if gpio else 1)
        current = self._resources if gpio else self._methods
        if current is not None and not refresh:
            return current
        previous_deadline = self._deadline
        if self._deadline is None:
            self._deadline = monotonic() + self._settings.discovery_timeout
        try:
            count = field(self._stateful(group, 0), "count", int, minimum=1,
                          maximum=self._settings.max_resources if gpio else self._settings.max_methods)
            records = {}
            for index in range(count):
                values = self._stateful(group, 1, {"index": index})
                name = field(values, "name", str)
                if not valid_name(name) or name in records:
                    raise ProtocolError("Invalid or duplicate registered name")
                if gpio:
                    caps = field(values, "caps", int, minimum=1, maximum=255)
                    records[name] = ResourceInfo(name, Capability(caps))
                else:
                    ops = field(values, "ops", int, minimum=1, maximum=2)
                    records[name] = MethodInfo(name, MethodOperation(ops))
            if current is not None and records != current:
                raise ProtocolError("Registered catalogue changed within a connection generation")
            if gpio:
                self._resources = records
            else:
                self._methods = records
            return records
        finally:
            self._deadline = previous_deadline

    def _validate_mapping(self):
        if not self._mapping:
            return
        for entry in self._mapping.values():
            resource = self._resources.get(entry.name)
            if resource is None:
                raise ConfigurationError(f"Mapped resource {entry.name!r} is not registered")
            caps = resource.caps
            compatible = (
                bool(caps & Capability.READ) if entry.kind == "fixed-input" else
                bool(caps & Capability.WRITE) if entry.kind == "fixed-output" else
                bool((caps & Capability.READ and caps & (Capability.MODE_INPUT |
                     Capability.MODE_INPUT_PULLUP)) or (caps & Capability.WRITE and caps &
                                                         Capability.MODE_OUTPUT))
            )
            if not compatible or (entry.cleanup == "release" and not caps & Capability.RELEASE):
                raise ConfigurationError(f"Mapped resource {entry.name!r} has incompatible capabilities")

    @property
    def gpio(self) -> NativeGPIO:
        """Return the native named GPIO interface for the current session.

        Discover the GPIO catalogue if needed. Raises
        UnsupportedOperationError if the GPIO contract is unavailable.
        Obtain a fresh handle after reconnect.
        """
        from .native_gpio import NativeGPIO
        with self._operation():
            self._catalogue(64)
            return NativeGPIO(self, self._generation)

    @property
    def arduino(self) -> Arduino:
        """Return the Arduino-style interface to the same named GPIO resources.

        Uses registered resource names, not physical pin numbers. Obtain a
        fresh handle after reconnect.
        """
        from .arduino import Arduino
        return Arduino(self.gpio)

    @property
    def rpc(self) -> RPCProxy:
        """Return a named-method proxy tied to the current session.

        Invoke registered methods as rpc.method(**arguments), or use
        rpc[name](**arguments) for arbitrary registered names. Calls use
        the same identity checks, result dictionaries and exceptions as
        call(). Obtain a fresh proxy after reconnect.
        """
        from .rpc import RPCProxy
        with self._operation():
            return RPCProxy(self, self._generation)

    def methods(self, refresh: bool = False) -> Mapping[str, MethodInfo]:
        """Return a read-only mapping of registered names to MethodInfo records.

        Set refresh to True to request the catalogue again; a change within
        the same session is a ProtocolError. If the named method service
        is absent, return an empty mapping. Discovery does not invoke methods.
        """
        with self._operation():
            if 66 not in self._services:
                return MappingProxyType({})
            return MappingProxyType(dict(self._catalogue(66, refresh)))

    def call(self, name: str, arguments: Mapping | None = None) -> dict:
        """Invoke a named sketch method using its registered READ or WRITE operation.

        Args:
            name: Case-sensitive registered method name (1-24 ASCII characters),
                starting with an alphanumeric and followed by alphanumerics,
                underscores, periods or hyphens.
            arguments: Optional flat mapping of up to 14 fields. Keys must be
                1-24 printable non-space ASCII characters; sid, method, rc
                and err are reserved. Values may be bool, int (-2**63 through
                2**64-1), UTF-8 str or bytes. Packet limits may be stricter.

        Returns:
            A dictionary of application result fields (session token removed).

        Requires an explicitly confirmed expected application and version.
        Raises ConfigurationError for invalid arguments or identity,
        UnsupportedOperationError for an unknown method or missing contract,
        or PinBridgeError for a failed request. Even READ may have
        application-defined side effects; existing Pi GPIO bindings may
        be invalidated. Calls are not automatically replayed.
        """
        name_arg(name)
        with self._operation():
            self._check_expected(required=True)
            method = self._catalogue(66).get(name)
            if method is None:
                raise UnsupportedOperationError(f"Unknown registered method {name!r}")
            from ._codec import arguments as validate_arguments
            params = validate_arguments(arguments, {"sid", "method", "rc", "err"}, 14)
            try:
                values = self._stateful(66, 2, {"method": name, **params},
                                        write=method.ops == MethodOperation.WRITE, method=name)
                return flat_result(values, {"sid", "method", "rc", "err"})
            finally:
                # Application callbacks may change resource state independently.
                self._invalidate_bindings()

    def service(self, name: str, *, major: int, minor: int = 0, group: int | None = None) -> Service:
        """Resolve a custom SMP service by its registered contract and version.

        Args:
            name: Exact service contract name.
            major: Required major version (0-65535).
            minor: Minimum minor version (0-65535; default 0).
            group: Optional numeric group ID (256-65535) to disambiguate.

        Return a Service handle tied to the current session. Raises
        UnsupportedOperationError if there is no unique matching service.
        Obtain a fresh handle after reconnect.
        """
        from .services import Service
        if not isinstance(name, str) or not name:
            raise ConfigurationError("Expected a custom service contract name")
        uint_arg(major, 65535, "Major version")
        uint_arg(minor, 65535, "Minimum minor version")
        if group is not None:
            uint_arg(group, 65535, "Group")
            if group < 256:
                raise ConfigurationError("Custom service groups begin at 256")
        with self._operation():
            matches = [info for info in self._services.values()
                       if info.group >= 256 and info.name == name and info.major == major
                       and info.minor >= minor and (group is None or group == info.group)]
            if len(matches) != 1:
                raise UnsupportedOperationError("Custom service unavailable or ambiguous; specify group")
            return Service(self, self._generation, matches[0])

    def _version(self, name):
        return self._versions.get(name, 0)

    def _mutated(self, name):
        self._versions[name] = self._version(name) + 1

    def _invalidate_bindings(self):
        if self._resources:
            for name in self._resources:
                self._mutated(name)

    def close(self) -> None:
        """Close the transport and discard local session state.

        Returns None. Safe to call when already closed. Does not invoke
        RELEASE or any other application callback, or restore output states.
        Raises ConnectionError if closing the transport fails.
        """
        with self._lock:
            engine, self._engine = self._engine, None
            self._state = ConnectionState.CLOSED
            self._clear_session()
            if engine is not None:
                try:
                    engine.close()
                except Exception:
                    raise ConnectionError("Could not close PinBridge transport") from None

    def reconnect(self, port: str | None = None) -> PinBridge:
        """Close the old connection and establish a fresh session.

        If port is supplied, use that serial port instead of the previous
        one. Return this client. Old service handles are invalidated and
        Pi GPIO setup must be repeated. Does not replay prior commands,
        release resources or restore GPIO/application state.
        """
        with self._lock:
            settings = replace(self._settings, port=port) if port is not None else self._settings
            self.close()
            self._settings = settings
            return self.connect()

    def __enter__(self):
        """Connect and return this client for use in a with statement."""
        return self.connect()

    def __exit__(self, exc_type, exc, traceback):
        """Close the connection without suppressing an exception from the with block."""
        self.close()
