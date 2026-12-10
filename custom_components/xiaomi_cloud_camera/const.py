"""Constantes de la integración."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "xiaomi_cloud_camera"

CONF_REGION: Final = "region"
CONF_CREDENTIALS: Final = "credentials"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_STREAM_MODE: Final = "stream_mode"
CONF_STREAMER_URL: Final = "streamer_url"
CONF_QUALITY: Final = "quality"

DEFAULT_SCAN_INTERVAL: Final = 60  # segundos
MIN_SCAN_INTERVAL: Final = 30
MAX_SCAN_INTERVAL: Final = 900
DEVICE_LIST_EVERY: Final = 5  # la lista de dispositivos (online/offline) cada N sondeos
SPEC_CACHE_TTL: Final = timedelta(days=30)
EVENT_IMAGE_TTL: Final = timedelta(seconds=60)

STREAM_AUTO: Final = "auto"
STREAM_STREAMER: Final = "streamer"
STREAM_CLOUD: Final = "cloud"
STREAM_NONE: Final = "none"
STREAM_MODES: Final = [STREAM_AUTO, STREAM_STREAMER, STREAM_CLOUD, STREAM_NONE]

QUALITIES: Final = ["auto", "hd", "sd"]
DEFAULT_QUALITY: Final = "sd"
#: Plantilla por defecto del servicio de streaming (fase 2, complemento ``xiaomi-cloud-streamer``).
DEFAULT_STREAMER_URL: Final = "rtsp://127.0.0.1:8554/{did}?quality={quality}"

PLATFORMS: Final = [
    "binary_sensor",
    "button",
    "camera",
    "number",
    "select",
    "sensor",
    "switch",
    "text",
]
