"""Iconos de entidades por servicio/propiedad MIoT."""

from custom_components.xiaomi_cloud_camera.entity import icon_for


def test_icon_for() -> None:
    assert icon_for("camera-control", "night-shot") == "mdi:weather-night"
    assert icon_for("other-functions", "restart-device") == "mdi:restart"
    assert icon_for("camera-control", "desconocida") is None
