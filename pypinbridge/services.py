"""Contract-resolved custom application services sharing the connection."""

from ._codec import arguments, flat_result, uint_arg


class Service:
    """Invoke commands on a contract-resolved custom SMP service.

    Obtain this handle from bridge.service(); info contains the immutable
    ServiceInfo for that contract. Commands and argument/result schemas
    are defined by the sketch. Both read and write may have side effects
    and invalidate Pi GPIO bindings. Requests are not automatically
    replayed. Obtain a fresh handle after reconnect.

    Invalid arguments raise ConfigurationError; remote and communication
    failures raise PinBridgeError subclasses.
    """

    def __init__(self, bridge, generation, info):
        """Bind a resolved ServiceInfo to a client and its session generation."""
        self._bridge = bridge
        self._generation = generation
        self.info = info

    def _invoke(self, command, values, write):
        uint_arg(command, 255, "Command ID")
        params = arguments(values, {"sid", "rc", "err"}, 15)
        with self._bridge._operation(self._generation):
            try:
                result = self._bridge._stateful(self.info.group, command, params, write=write)
                return flat_result(result, {"sid", "rc", "err"})
            finally:
                self._bridge._invalidate_bindings()

    def read(self, command, arguments=None):
        """Send an SMP READ command (integer 0-255) to this service.

        arguments is None or a flat mapping of up to 15 fields with
        1-24 printable non-space ASCII character keys; sid, rc and err
        are reserved. Values may be bool, int (-2**63 through 2**64-1),
        UTF-8 str or bytes. Negotiated packet limits also apply.

        Return a dictionary of application result fields, with the session
        token removed. Consult the service contract for command semantics.
        """
        return self._invoke(command, arguments, False)

    def write(self, command, arguments=None):
        """Send an SMP WRITE command (integer 0-255) to this service.

        Accepts the same optional flat argument mapping and returns the same
        result dictionary as read(). Consult the service contract for
        command semantics, value constraints and side effects.
        """
        return self._invoke(command, arguments, True)
