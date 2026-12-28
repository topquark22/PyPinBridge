"""A deliberately limited RPi.GPIO-compatible facade over named resources.

Import has no I/O side effects. Configure an explicit application mapping
before setup, either through configure() or PYPINBRIDGE_CONFIG.
"""

from dataclasses import dataclass
from threading import RLock

from ._codec import digital_arg
from .client import PinBridge
from .config import BOARD_TO_BCM
from .errors import (ConfigurationError, ConnectionError, PartialOperationError,
                     PinBridgeError, UnsupportedOperationError)
from .models import Capability, ConnectionState, Mode

# Facade symbols, not wire mode values.
BCM = 11
BOARD = 10
IN = 1
OUT = 0
HIGH = 1
LOW = 0
PUD_OFF = 20
PUD_DOWN = 21
PUD_UP = 22


@dataclass(frozen=True)
class _Binding:
    name: str
    direction: int
    pull: int
    cleanup: str
    version: int


def _channels(value):
    channels = list(value) if isinstance(value, (list, tuple)) else [value]
    if not channels or any(type(channel) is not int for channel in channels) or (
            len(set(channels)) != len(channels)):
        raise ConfigurationError("Expected one or more unique integer GPIO channels")
    return channels


def _levels(value, count, *, allow_none=False):
    values = list(value) if isinstance(value, (list, tuple)) else [value] * count
    if len(values) != count:
        raise ConfigurationError("GPIO value count does not match channel count")
    return [None if item is None and allow_none else digital_arg(item) for item in values]


class GPIOFacade:
    """Provide a limited RPi.GPIO-compatible view of one PinBridge controller.

    Module-level functions use a shared default instance. Configure an
    explicit application-specific BCM mapping, and choose BCM or BOARD
    numbering before channel operations. Call setup before input/output.
    The facade supports digital operations only; unavailable features
    raise UnsupportedOperationError.

    Invalid arguments or binding state raise ConfigurationError.
    Communication and remote failures raise PinBridgeError subclasses.
    Native writes to a resource or RPC callbacks may invalidate bindings;
    repeat setup where needed, and after reconnect. Batch operations run
    sequentially and are not atomic.
    """

    def __init__(self):
        """Create an independent facade with no connection or channel bindings."""
        self._lock = RLock()
        self._client = None
        self._mode = None
        self._generation = None
        self._bindings = {}

    def configure(self, client=None, **kwargs):
        """Bind an existing PinBridge client or construct one using kwargs.

        Supply either client (a PinBridge instance) or arguments accepted by
        PinBridge, not both. Does not open a new connection. The current
        facade connection must be closed with no remaining bindings before
        reconfiguring. Returns None. The facade's close closes a shared client.
        """
        with self._lock:
            self._sync_generation()
            if self._bindings or (self._client and self._client.state is not ConnectionState.CLOSED):
                raise ConfigurationError("Close the current GPIO connection before reconfiguring")
            if client is not None and (not isinstance(client, PinBridge) or kwargs):
                raise ConfigurationError("Supply a PinBridge instance or configuration arguments")
            self._client = client if client is not None else PinBridge(**kwargs)
            self._generation = None

    def setmode(self, mode):
        """Select GPIO.BCM numbering or GPIO.BOARD physical header numbering.

        Returns None. A conflicting mode requires full cleanup or close first.
        BOARD numbers refer to the Pi header and translate to the BCM mapping.
        """
        if type(mode) is not int or mode not in (BCM, BOARD):
            raise ConfigurationError("GPIO numbering must be BCM or BOARD")
        with self._lock:
            if self._mode is not None and self._mode != mode:
                raise ConfigurationError("Call GPIO.cleanup() before changing numbering mode")
            self._mode = mode

    def getmode(self):
        """Return the selected BCM or BOARD constant, or None if unset."""
        with self._lock:
            return self._mode

    def _sync_generation(self):
        if self._client is not None and (
                self._client.state is not ConnectionState.READY
                or self._generation != self._client.generation):
            self._bindings.clear()
            self._generation = None

    def _connection(self, channels, *, require_bound=False):
        if self._mode is None:
            raise ConfigurationError("Set GPIO.BCM or GPIO.BOARD before channel operations")
        if self._client is None:
            self._client = PinBridge()
        if not self._client.mapping:
            raise ConfigurationError("GPIO compatibility requires an explicit application-specific mapping")
        for channel in channels:
            self._entry(self._client, channel)
        self._sync_generation()
        if require_bound and self._client.state is ConnectionState.CLOSED:
            raise ConfigurationError("Call GPIO.setup before input or output")
        if self._client.state is ConnectionState.CLOSED:
            self._client.connect()
        if self._client.state is not ConnectionState.READY:
            raise ConnectionError("GPIO connection requires explicit recovery")
        self._sync_generation()
        self._generation = self._client.generation
        return self._client

    def _bcm(self, channel):
        if self._mode is None:
            raise ConfigurationError("Set GPIO numbering mode first")
        if self._mode == BOARD:
            result = BOARD_TO_BCM.get(channel)
        else:
            result = channel if 0 <= channel <= 27 else None
        if result is None:
            raise ConfigurationError(f"Channel {channel} is not a GPIO")
        return result

    def _entry(self, bridge, channel):
        bcm = self._bcm(channel)
        entry = bridge.mapping.get(bcm)
        if entry is None:
            raise ConfigurationError(f"Channel {channel} is not mapped")
        return bcm, entry

    def _bound(self, bridge, channel):
        bcm, entry = self._entry(bridge, channel)
        binding = self._bindings.get(bcm)
        if binding is None or binding.version != bridge._version(entry.name):
            raise ConfigurationError(f"Channel {channel} requires setup")
        return bcm, binding

    def setup(self, channel, direction, pull_up_down=PUD_OFF, initial=None):
        """Prepare one mapped channel or a list/tuple of unique mapped channels.

        Args:
            channel: Integer channel(s) in the selected numbering mode.
            direction: GPIO.IN or GPIO.OUT.
            pull_up_down: GPIO.PUD_OFF (default) or GPIO.PUD_UP for inputs;
                pull-down is unsupported.
            initial: Optional bool or integer 0/1 for outputs, either one
                level for all channels or a list/tuple matching the channels.

        Connect automatically if closed. Configurable resources invoke MODE;
        fixed resources must match the declared direction and pull policy.
        For fixed outputs, an initial value invokes WRITE. Returns None.
        Conflicting setup requires cleanup first. A failed multi-channel
        dispatch raises PartialOperationError; earlier changes are retained.
        """
        channels = _channels(channel)
        if type(direction) is not int or direction not in (IN, OUT):
            raise ConfigurationError("GPIO direction must be IN or OUT")
        if type(pull_up_down) is not int or pull_up_down not in (PUD_OFF, PUD_UP):
            raise UnsupportedOperationError("Only PUD_OFF and PUD_UP are supported")
        values = _levels(initial, len(channels), allow_none=True)
        if direction == IN and any(value is not None for value in values):
            raise ConfigurationError("Initial level is only valid for an output")
        if direction == OUT and pull_up_down != PUD_OFF:
            raise ConfigurationError("Pull configuration is only valid for an input")

        with self._lock:
            bridge = self._connection(channels)
            with bridge._operation(self._generation):
                gpio = bridge.gpio
                resources = gpio.resources()
                planned = []
                for logical, initial_value in zip(channels, values):
                    bcm, entry = self._entry(bridge, logical)
                    caps = resources[entry.name].caps
                    previous = self._bindings.get(bcm)
                    if previous and previous.version == bridge._version(entry.name) and (
                            previous.direction, previous.pull) != (direction, pull_up_down):
                        raise ConfigurationError(f"Clean up channel {logical} before conflicting setup")
                    required = Capability.READ if direction == IN else Capability.WRITE
                    if not caps & required:
                        raise UnsupportedOperationError(f"Channel {logical} lacks {required.name}")
                    mode = None
                    if entry.kind == "configurable":
                        mode = (Mode.OUTPUT if direction == OUT else Mode.INPUT_PULLUP
                                if pull_up_down == PUD_UP else Mode.INPUT)
                        if not caps & Capability(16 << int(mode)):
                            raise UnsupportedOperationError(f"Channel {logical} lacks requested MODE")
                    elif entry.kind == "fixed-input":
                        if direction != IN or pull_up_down != (
                                PUD_UP if entry.pull == "up" else PUD_OFF):
                            raise ConfigurationError(f"Channel {logical} has fixed input/pull semantics")
                    elif direction != OUT:
                        raise ConfigurationError(f"Channel {logical} has fixed output semantics")
                    planned.append((logical, bcm, entry, mode, initial_value))

                completed = []
                for logical, bcm, entry, mode, initial_value in planned:
                    try:
                        if mode is not None:
                            gpio.setup(entry.name, mode, initial_value)
                        elif direction == OUT and initial_value is not None:
                            gpio.write(entry.name, initial_value)
                        self._bindings[bcm] = _Binding(entry.name, direction, pull_up_down,
                                                       entry.cleanup, bridge._version(entry.name))
                        completed.append(logical)
                    except PinBridgeError as exc:
                        self._bindings.pop(bcm, None)
                        if len(channels) == 1:
                            raise
                        raise PartialOperationError(completed, logical, exc) from exc

    def input(self, channel):
        """Return the digital level (integer 0 or 1) of one mapped channel.

        The channel must have a current setup binding and READ capability.
        """
        if type(channel) is not int:
            raise ConfigurationError("GPIO.input accepts one integer channel")
        with self._lock:
            bridge = self._connection([channel], require_bound=True)
            with bridge._operation(self._generation):
                _, binding = self._bound(bridge, channel)
                return bridge.gpio.read(binding.name)

    def output(self, channel, value):
        """Write digital level(s) to one or more configured output channels.

        channel is an integer or a list/tuple of unique integers. value is
        a bool or integer 0/1, or a matching list/tuple of levels. Returns
        None. The channels must have current OUT bindings. Multi-channel
        dispatch is sequential and a failure raises PartialOperationError
        without undoing completed writes.
        """
        channels = _channels(channel)
        values = _levels(value, len(channels))
        with self._lock:
            bridge = self._connection(channels, require_bound=True)
            with bridge._operation(self._generation):
                planned = []
                gpio = bridge.gpio
                resources = gpio.resources()
                for logical, level in zip(channels, values):
                    bcm, binding = self._bound(bridge, logical)
                    if binding.direction != OUT or not resources[binding.name].caps & Capability.WRITE:
                        raise ConfigurationError(f"Channel {logical} is not a writable output")
                    planned.append((logical, bcm, binding, level))
                completed = []
                for logical, bcm, binding, level in planned:
                    try:
                        gpio.write(binding.name, level)
                        self._bindings[bcm] = _Binding(binding.name, binding.direction,
                                                       binding.pull, binding.cleanup,
                                                       bridge._version(binding.name))
                        completed.append(logical)
                    except PinBridgeError as exc:
                        self._bindings.pop(bcm, None)
                        if len(channels) == 1:
                            raise
                        raise PartialOperationError(completed, logical, exc) from exc

    def cleanup(self, channel=None):
        """Remove setup bindings for selected channels, or all if channel is None.

        channel may be one integer or a list/tuple of unique integers.
        For a local-only mapping, only local bookkeeping is cleared; for
        a release mapping, invoke the sketch's RELEASE callback. Full
        cleanup also clears numbering mode but leaves the connection open.
        Returns None. A failed multi-channel dispatch may raise
        PartialOperationError; no rollback is attempted.
        """
        channels = None if channel is None else _channels(channel)
        with self._lock:
            self._sync_generation()
            if not self._bindings:
                if channels is None:
                    self._mode = None
                else:
                    if self._client is None:
                        self._client = PinBridge()
                    for logical in channels:
                        self._entry(self._client, logical)
                return
            bridge = self._client
            with bridge._operation(self._generation):
                gpio = bridge.gpio
                resources = gpio.resources()
                if channels is None:
                    # Report channels using the selected numbering convention.
                    reverse = {bcm: board for board, bcm in BOARD_TO_BCM.items()}
                    channels = [reverse[bcm] if self._mode == BOARD else bcm
                                for bcm in self._bindings]
                    all_channels = True
                else:
                    all_channels = False
                planned = []
                for logical in channels:
                    bcm, entry = self._entry(bridge, logical)
                    binding = self._bindings.get(bcm)
                    if binding is None:
                        continue
                    if binding.cleanup == "release" and not resources[entry.name].caps & Capability.RELEASE:
                        raise UnsupportedOperationError(f"Channel {logical} lacks RELEASE")
                    planned.append((logical, bcm, binding))
                completed = []
                for logical, bcm, binding in planned:
                    try:
                        if binding.cleanup == "release":
                            gpio.release(binding.name)
                        del self._bindings[bcm]
                        completed.append(logical)
                    except PinBridgeError as exc:
                        if len(channels) == 1:
                            raise
                        raise PartialOperationError(completed, logical, exc) from exc
                if all_channels:
                    self._mode = None

    def close(self):
        """Close the configured client (including a shared client) and clear bindings.

        Returns None. Resets numbering mode but retains the configured client.
        Does not implicitly release resources or change output levels.
        """
        with self._lock:
            try:
                if self._client is not None:
                    self._client.close()
            finally:
                self._bindings.clear()
                self._generation = self._mode = None

    def _unsupported(self, *args, **kwargs):
        """Raise UnsupportedOperationError for an unsupported RPi.GPIO feature.

        Used by the PWM, event/edge detection and gpio_function entry points.
        """
        raise UnsupportedOperationError("This RPi.GPIO feature is not supported by PinBridge")


_default = GPIOFacade()

configure = _default.configure
setmode = _default.setmode
getmode = _default.getmode
setup = _default.setup
input = _default.input
output = _default.output
cleanup = _default.cleanup
close = _default.close

PWM = _default._unsupported
add_event_detect = _default._unsupported
add_event_callback = _default._unsupported
remove_event_detect = _default._unsupported
event_detected = _default._unsupported
wait_for_edge = _default._unsupported
gpio_function = _default._unsupported


def setwarnings(enabled):
    """Accept a boolean warning preference for RPi.GPIO compatibility.

    Returns None and has no effect; this facade emits no native GPIO
    warnings. Non-boolean arguments raise ConfigurationError.
    """
    if type(enabled) is not bool:
        raise ConfigurationError("setwarnings expects a boolean")
