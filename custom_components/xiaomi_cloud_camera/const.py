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
STREAM_NATIVE: Final = "native"
STREAM_NONE: Final = "none"
STREAM_MODES: Final = [STREAM_AUTO, STREAM_STREAMER, STREAM_NATIVE, STREAM_CLOUD, STREAM_NONE]

QUALITIES: Final = ["auto", "hd", "sd"]
DEFAULT_QUALITY: Final = "sd"
#: Plantilla del complemento "Xiaomi Cloud Streamer" (go2rtc). ``{stream}`` es ``<did>`` (SD) o
#: ``<did>_hd`` (HD), ya convertidos a H.264 + AAC. También acepta ``{did}``, ``{model}`` y
#: ``{quality}``.
DEFAULT_STREAMER_URL: Final = "rtsp://127.0.0.1:8655/{stream}"
#: Valor por defecto de la versión 0.1.x, se migra al nuevo automáticamente.
OLD_STREAMER_URL: Final = "rtsp://127.0.0.1:8554/{did}?quality={quality}"
#: API de go2rtc del complemento, para las imágenes fijas (mismo host que la URL RTSP).
STREAMER_API_PORT: Final = 11984
STREAMER_SNAPSHOT_TTL: Final = timedelta(minutes=5)
STREAMER_CHECK_TTL: Final = timedelta(seconds=30)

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
