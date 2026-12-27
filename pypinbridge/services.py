"""Contract-resolved custom application services sharing the connection."""

from ._codec import arguments, flat_result, uint_arg


class Service:
    def __init__(self, bridge, generation, info):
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
        return self._invoke(command, arguments, False)

    def write(self, command, arguments=None):
        return self._invoke(command, arguments, True)
