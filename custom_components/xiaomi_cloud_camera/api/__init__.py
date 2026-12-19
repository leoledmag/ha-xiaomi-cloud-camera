"""Cliente de la nube de Xiaomi independiente de Home Assistant (testeable por separado)."""

from .auth import XiaomiAuth, XiaomiCredentials, mask
from .cloud import REGIONS, XiaomiCloudClient, XiaomiDevice
from .exceptions import (
    XiaomiApiError,
    XiaomiAuthError,
    XiaomiCaptchaRequired,
    XiaomiCloudError,
    XiaomiConnectionError,
    XiaomiVerificationRequired,
)
from .miot_spec import MiotAction, MiotProperty, MiotService, MiotSpec, MiotSpecClient

__all__ = [
    "REGIONS",
    "MiotAction",
    "MiotProperty",
    "MiotService",
    "MiotSpec",
    "MiotSpecClient",
    "XiaomiApiError",
    "XiaomiAuth",
    "XiaomiAuthError",
    "XiaomiCaptchaRequired",
    "XiaomiCloudClient",
    "XiaomiCloudError",
    "XiaomiConnectionError",
    "XiaomiCredentials",
    "XiaomiDevice",
    "XiaomiVerificationRequired",
    "mask",
]
