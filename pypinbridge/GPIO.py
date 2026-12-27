"""Native named GPIO API; the Arduino sketch owns hardware and mode state."""

from collections.abc import Iterable, Mapping
from types import MappingProxyType

from ._codec import digital_arg, field, name_arg, uint_arg
from .errors import (ConfigurationError, PartialOperationError, PinBridgeError,
                     UnsupportedOperationError)
from .models import Capability, Mode, ResourceInfo


def mode_arg(mode):
    if type(mode) not in (int, Mode):
        raise ConfigurationError("Expected Mode.INPUT, Mode.INPUT_PULLUP or Mode.OUTPUT")
    try:
        return Mode(mode)
    except ValueError:
        raise ConfigurationError("Unsupported resource mode") from None


class NativeGPIO:
    def __init__(self, bridge, generation):
        self._bridge = bridge
        self._generation = generation

    def resources(self, refresh: bool = False) -> Mapping[str, ResourceInfo]:
        with self._bridge._operation(self._generation):
            return MappingProxyType(dict(self._bridge._catalogue(64, refresh)))

    def _require(self, name, cap):
        name_arg(name)
        resource = self._bridge._catalogue(64).get(name)
        if resource is None:
            raise UnsupportedOperationError(f"Unknown registered resource {name!r}")
        if not resource.caps & cap:
            raise UnsupportedOperationError(f"Resource {name!r} does not support {cap.name}")
        return resource

    def _request(self, name, cap, command, fields=None, *, write=False):
        with self._bridge._operation(self._generation):
            self._require(name, cap)
            try:
                return self._bridge._stateful(64, command, {"name": name, **(fields or {})},
                                               write=write, resource=name)
            finally:
                if write:
                    self._bridge._mutated(name)

    def setup(self, name: str, mode: Mode | int, initial: int | bool | None = None) -> None:
        mode = mode_arg(mode)
        fields = {"mode": int(mode)}
        if initial is not None:
            if mode != Mode.OUTPUT:
                raise ConfigurationError("Initial level is only valid for OUTPUT")
            fields["value"] = digital_arg(initial)
        self._request(name, Capability(16 << int(mode)), 2, fields, write=True)

    def read(self, name: str) -> int:
        with self._bridge._operation(self._generation):
            return field(self._request(name, Capability.READ, 3), "value", int,
                         minimum=0, maximum=1)

    def write(self, name: str, value: int | bool) -> None:
        self._request(name, Capability.WRITE, 4, {"value": digital_arg(value)}, write=True)

    def analog_read(self, name: str) -> int:
        with self._bridge._operation(self._generation):
            return field(self._request(name, Capability.ANALOG, 5), "value", int,
                         minimum=0, maximum=1023)

    def pwm(self, name: str, duty: int) -> None:
        self._request(name, Capability.PWM, 6, {"duty": uint_arg(duty, 255, "PWM duty")},
                      write=True)

    def release(self, name: str) -> None:
        self._request(name, Capability.RELEASE, 7, write=True)

    def cleanup(self, names: str | Iterable[str]) -> None:
        if isinstance(names, str):
            names = [names]
        try:
            selected = list(names)
        except TypeError:
            raise ConfigurationError("Select one or more registered resource names") from None
        if not selected or any(not isinstance(name, str) for name in selected) or (
                len(set(selected)) != len(selected)):
            raise ConfigurationError("Select unique registered resource names")
        with self._bridge._operation(self._generation):
            for name in selected:
                self._require(name, Capability.RELEASE)
            completed = []
            for name in selected:
                try:
                    self.release(name)
                    completed.append(name)
                except PinBridgeError as exc:
                    raise PartialOperationError(completed, name, exc) from exc
