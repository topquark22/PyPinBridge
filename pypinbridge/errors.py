"""Public exceptions; no smpclient exception types escape the public API."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RequestContext:
    """Identify an SMP request by group, command, operation and sequence.

    Resource and method names are optional.
    """

    group: int
    command: int
    operation: str
    sequence: int
    resource: str | None = None
    method: str | None = None


class PinBridgeError(Exception):
    """Base exception for PyPinBridge errors.

    context optionally identifies the request. outcome_unknown indicates
    that an operation may have executed even though its result is uncertain;
    do not blindly repeat a failed write.
    """

    def __init__(self, message, *, context=None, outcome_unknown=False):
        """Store an error message, optional RequestContext and outcome uncertainty flag."""
        super().__init__(message)
        self.context = context
        self.outcome_unknown = outcome_unknown


class ConfigurationError(PinBridgeError, ValueError):
    """Invalid configuration, application identity or argument.

    The intended application callback was not dispatched, although
    connection or discovery requests may already have taken place.
    """


class UnsupportedOperationError(PinBridgeError):
    """Operation or service is not available in the discovered contract."""


class ConnectionError(PinBridgeError):
    """The connection is closed, unusable, or could not be opened."""


class RequestTimeoutError(ConnectionError):
    """A bounded SMP transaction did not receive its acknowledgement."""


class ProtocolError(PinBridgeError):
    """A received packet or discovery result violates the protocol."""


class ManagementError(PinBridgeError):
    """Represent an SMP management-level error.

    code (also rc) is the numeric error code; symbol is its recognized
    name, or None. The operation's outcome is conservatively unknown.
    """

    def __init__(self, code, *, context):
        """Create an error with the management code and request context."""
        self.code = self.rc = code
        self.symbol = {
            3: "INVALID", 5: "NOT_FOUND", 7: "MESSAGE_SIZE",
            8: "NOT_SUPPORTED", 12: "VERSION_TOO_OLD", 13: "VERSION_TOO_NEW",
        }.get(code)
        super().__init__(f"SMP management error {code}" +
                         (f" ({self.symbol})" if self.symbol else ""),
                         context=context, outcome_unknown=True)


class ServiceError(PinBridgeError):
    """Represent an SMP group-specific error, including application errors.

    group (also error_group) identifies the service, code (also rc) is
    the numeric error, and symbol is its recognized name or None.
    The operation's outcome is conservatively unknown.
    """

    def __init__(self, group, code, *, context):
        """Create a service error for the group, error code and request context."""
        self.group = self.error_group = group
        self.code = self.rc = code
        self.symbol = {
            64: {1: "BAD_RESOURCE", 3: "UNSUPPORTED", 4: "BAD_MODE",
                 5: "BAD_VALUE", 6: "NOT_CONFIGURED", 7: "WRONG_MODE",
                 8: "FAILED", 9: "BUSY"},
            65: {1: "NO_SESSION"},
            66: {1: "BAD_METHOD"},
        }.get(group, {}).get(code)
        super().__init__(f"SMP service error {group}:{code}" +
                         (f" ({self.symbol})" if self.symbol else ""),
                         context=context, outcome_unknown=True)


class SessionLostError(ServiceError):
    """The controller no longer recognizes this logical session."""


class PartialOperationError(PinBridgeError):
    """Report a failed sequential batch, with no rollback.

    completed is a tuple of acknowledged earlier items; failed identifies
    the failed item and cause is its original PinBridgeError. Subsequent
    items were not attempted. Request context and outcome uncertainty
    are inherited from cause.
    """
    def __init__(self, completed, failed, cause):
        """Record completed items, the failed item and the original PinBridgeError."""
        self.completed = tuple(completed)
        self.failed = failed
        self.cause = cause
        super().__init__(f"Operation failed at {failed!r} after {len(completed)} completed item(s): {cause}",
                         context=cause.context, outcome_unknown=cause.outcome_unknown)
