"""Ayudantes del complemento de streaming en la entidad cámara."""

from __future__ import annotations

import asyncio

import pytest

from custom_components.xiaomi_cloud_camera.camera import (
    port_open,
    streamer_frame_url,
    streamer_source,
)
from custom_components.xiaomi_cloud_camera.const import DEFAULT_STREAMER_URL


def test_streamer_source_quality() -> None:
    assert streamer_source(DEFAULT_STREAMER_URL, "1022", "m", "sd") == "rtsp://127.0.0.1:8655/1022"
    assert (
        streamer_source(DEFAULT_STREAMER_URL, "1022", "m", "hd") == "rtsp://127.0.0.1:8655/1022_hd"
    )
    assert streamer_source(DEFAULT_STREAMER_URL, "1022", "m", "auto").endswith("/1022_hd")
    custom = "rtsp://x:1/{did}?q={quality}&m={model}"
    assert (
        streamer_source(custom, "7", "isa.camera.hlc7", "sd")
        == "rtsp://x:1/7?q=sd&m=isa.camera.hlc7"
    )


def test_streamer_frame_url() -> None:
    assert (
        streamer_frame_url(DEFAULT_STREAMER_URL, "1022")
        == "http://127.0.0.1:11984/api/frame.jpeg?src=1022_raw"
    )
    assert streamer_frame_url("rtsp://[::1]:8655/{stream}", "1").startswith("http://[::1]:11984/")
    assert streamer_frame_url("{stream}", "1") is None


@pytest.mark.usefixtures("socket_enabled")
async def test_port_open() -> None:
    server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        assert await port_open(f"rtsp://127.0.0.1:{port}/{{stream}}")
    finally:
        server.close()
        await server.wait_closed()
    assert not await port_open(f"rtsp://127.0.0.1:{port}/x", wait=0.5)
    assert not await port_open("no-es-una-url")
