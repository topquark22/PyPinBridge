"""Public exceptions; no smpclient exception types escape the public API."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RequestContext:
    group: int
    command: int
    operation: str
    sequence: int
    resource: str | None = None
    method: str | None = None


class PinBridgeError(Exception):
    def __init__(self, message, *, context=None, outcome_unknown=False):
        super().__init__(message)
        self.context = context
        self.outcome_unknown = outcome_unknown


class ConfigurationError(PinBridgeError, ValueError):
    """Invalid local configuration or argument; no request was sent."""


class UnsupportedOperationError(PinBridgeError):
    """Operation or service is not available in the discovered contract."""


class ConnectionError(PinBridgeError):
    """The connection is closed, unusable, or could not be opened."""


class RequestTimeoutError(ConnectionError):
    """A bounded SMP transaction did not receive its acknowledgement."""


class ProtocolError(PinBridgeError):
    """A received packet or discovery result violates the protocol."""


class ManagementError(PinBridgeError):
    def __init__(self, code, *, context):
        self.code = self.rc = code
        self.symbol = {
            3: "INVALID", 5: "NOT_FOUND", 7: "MESSAGE_SIZE",
            8: "NOT_SUPPORTED", 12: "VERSION_TOO_OLD", 13: "VERSION_TOO_NEW",
        }.get(code)
        super().__init__(f"SMP management error {code}" +
                         (f" ({self.symbol})" if self.symbol else ""),
                         context=context, outcome_unknown=True)


class ServiceError(PinBridgeError):
    def __init__(self, group, code, *, context):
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
    """A sequential batch failed; completed lists acknowledged earlier items."""
    def __init__(self, completed, failed, cause):
        self.completed = tuple(completed)
        self.failed = failed
        self.cause = cause
        super().__init__(f"Operation failed at {failed!r} after {len(completed)} completed item(s): {cause}",
                         context=cause.context, outcome_unknown=cause.outcome_unknown)
