"""Platform-independent client for Arduino PinBridge controllers."""

from .client import PinBridge
from .config import ConnectionSettings, MappingEntry
from .errors import (ConfigurationError, ConnectionError, ManagementError,
                     PartialOperationError, PinBridgeError, ProtocolError,
                     RequestTimeoutError, ServiceError, SessionLostError,
                     UnsupportedOperationError)
from .models import (ApplicationInfo, Capability, ConnectionState, DeviceInfo,
                     MethodInfo, MethodOperation, Mode, PacketCapacity, ServiceInfo,
                     ResourceInfo)
from .rpc import RPC, RPCProxy

__version__ = "1.1.0"

__all__ = [
    "PinBridge", "RPC", "RPCProxy", "ConnectionSettings", "MappingEntry", "Mode", "Capability",
    "MethodOperation", "ConnectionState", "DeviceInfo", "ApplicationInfo",
    "ServiceInfo", "ResourceInfo", "MethodInfo", "PacketCapacity", "PinBridgeError",
    "ConfigurationError", "ConnectionError", "RequestTimeoutError", "ProtocolError",
    "ManagementError", "ServiceError", "SessionLostError", "UnsupportedOperationError",
    "PartialOperationError",
]
