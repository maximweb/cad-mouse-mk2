"""Host library for the CAD Mouse MK2 Settings CLI (USB CDC)."""

from .discovery import DeviceSession, PartialApplyError, connect_settings_port, identify_port, list_candidate_ports, probe_ports
from .maintenance import maintenance_request
from .settings import PARAMETER_TYPES, fetch_settings, prepare_patch, verify_set_response
from .transport import ProtocolError, exchange

__all__ = [
    "DeviceSession",
    "PARAMETER_TYPES",
    "PartialApplyError",
    "ProtocolError",
    "connect_settings_port",
    "exchange",
    "fetch_settings",
    "identify_port",
    "list_candidate_ports",
    "maintenance_request",
    "prepare_patch",
    "probe_ports",
    "verify_set_response",
]
