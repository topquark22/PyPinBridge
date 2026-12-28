"""Convenient keyword-argument calls to registered sketch methods."""

from ._codec import name_arg, valid_name
from .client import PinBridge
from .errors import ConfigurationError


class RPCProxy:
    """A session-bound view of the registered named-method interface.

    Obtain a proxy from bridge.rpc or with RPC(...) as rpc. Invoke a
    method by attribute or by name in brackets, passing keyword
    arguments and receiving a result dictionary. Method availability
    and argument values are validated when the callable is invoked.
    Attribute lookup alone does not perform I/O; use bridge.methods()
    for the actual catalogue. Proxies and saved callables become stale
    after reconnect. Errors and side effects are those of PinBridge.call().
    """

    def __init__(self, bridge: PinBridge, generation: int):
        """Bind to an existing connection generation; normally use bridge.rpc."""
        self._bridge = bridge
        self._generation = generation

    def __getattr__(self, name):
        """Return a callable for a public Python identifier; do not invoke it."""
        if not name.isidentifier() or not valid_name(name):
            raise AttributeError(name)
        return self[name]

    def __getitem__(self, name):
        """Return a keyword-only callable for a registered name.

        Bracket syntax supports protocol names that are not Python
        identifiers, Python keywords and names that collide with proxy
        attributes. Invalid names raise ConfigurationError. Unknown
        registered methods raise UnsupportedOperationError at invocation.
        """
        name_arg(name)

        def invoke(**arguments):
            """Invoke the named sketch method and return its result dictionary."""
            with self._bridge._operation(self._generation):
                return self._bridge.call(name, arguments)

        invoke.__name__ = name
        return invoke


class RPC:
    """Own a PinBridge connection for programs that only need named RPC.

    Use with RPC(port=..., app=..., appver=...) as rpc to connect and
    obtain an RPCProxy, then close automatically on exit. Configuration
    may instead provide the port and application identity/version.
    Ordinary RPC errors, identity checks and result dictionaries are
    inherited from PinBridge.call().
    """

    def __init__(self, port=None, *, app=None, appver=None, **kwargs):
        """Construct an RPC client without opening the transport.

        app and appver are shorthand for expected_app and
        expected_appver. Other keyword arguments are forwarded to
        PinBridge, including config, timeouts and transport_factory.
        GPIO discovery defaults to False unless a mapping requires it.
        Supplying both names for the same setting raises ConfigurationError.
        """
        for alias, value, setting in (("app", app, "expected_app"),
                                      ("appver", appver, "expected_appver")):
            if value is not None:
                if setting in kwargs:
                    raise ConfigurationError(f"Specify {alias} or {setting}, not both")
                kwargs[setting] = value
        kwargs.setdefault("discover_gpio", False)
        self._bridge = PinBridge(port, **kwargs)

    def connect(self) -> RPCProxy:
        """Connect and return a proxy; repeated calls while READY reuse the session."""
        self._bridge.connect()
        return self._bridge.rpc

    def close(self) -> None:
        """Close the owned connection without invoking application callbacks."""
        self._bridge.close()

    def __enter__(self) -> RPCProxy:
        """Connect and return the proxy for the duration of a with block."""
        return self.connect()

    def __exit__(self, exc_type, exc, traceback):
        """Close the owned connection without suppressing the block's exception."""
        self.close()
