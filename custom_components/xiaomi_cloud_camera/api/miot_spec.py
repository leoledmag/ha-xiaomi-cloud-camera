"""Descarga y análisis de especificaciones MIoT (https://home.miot-spec.com).

Cada propiedad se clasifica en una plataforma de Home Assistant según su formato y acceso:

=================  ===============  ==========================
Acceso             Formato          Plataforma
=================  ===============  ==========================
lectura+escritura  bool             switch
lectura+escritura  lista de valores select
lectura+escritura  rango numérico   number
lectura+escritura  string           text
solo lectura       bool             binary_sensor
solo lectura       otros            sensor
acción sin args    —                button (desactivado por defecto)
=================  ===============  ==========================
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import aiohttp

from .exceptions import XiaomiConnectionError

_LOGGER = logging.getLogger(__name__)

SPEC_HOSTS = ["https://miot-spec.org", "https://spec.miot-spec.com"]
TIMEOUT = aiohttp.ClientTimeout(total=60)

#: Servicios que no generan entidades (información del dispositivo o uso interno).
IGNORED_SERVICES = {
    "device-information",
    "camera-stream-for-amazon-alexa",
    "camera-stream-for-google-home",
    "p2p-stream",
}
#: Acciones que nunca se exponen como botón (destructivas).
DANGEROUS_ACTIONS = {"format"}

NUMERIC_FORMATS = {
    "uint8",
    "uint16",
    "uint32",
    "uint64",
    "int8",
    "int16",
    "int32",
    "int64",
    "float",
}


def _short(urn: str) -> str:
    """``urn:miot-spec-v2:property:night-shot:0000...`` → ``night-shot``."""
    parts = urn.split(":")
    return parts[3] if len(parts) > 3 else urn


@dataclass
class MiotProperty:
    siid: int
    piid: int
    name: str
    description: str
    format: str
    access: list[str]
    unit: str | None = None
    value_range: list[float] | None = None
    value_list: list[dict[str, Any]] = field(default_factory=list)
    service_name: str = ""

    @property
    def readable(self) -> bool:
        return "read" in self.access

    @property
    def writable(self) -> bool:
        return "write" in self.access

    @property
    def key(self) -> str:
        return f"{self.siid}.{self.piid}"

    @property
    def options(self) -> dict[int, str]:
        """Valor → etiqueta de una lista de valores (etiquetas únicas)."""
        out: dict[int, str] = {}
        seen: set[str] = set()
        for item in self.value_list:
            label = str(item.get("description") or item.get("value")).strip()
            if label in seen:
                label = f"{label} ({item.get('value')})"
            seen.add(label)
            out[item["value"]] = label
        return out

    @property
    def platform(self) -> str | None:
        if not self.readable and not self.writable:
            return None
        if self.writable and self.readable:
            if self.format == "bool":
                return "switch"
            if self.value_list:
                return "select"
            if self.format in NUMERIC_FORMATS and self.value_range:
                return "number"
            if self.format == "string":
                return "text"
            return None
        if self.readable:
            return "binary_sensor" if self.format == "bool" else "sensor"
        return None  # solo escritura: no se expone

    def coerce(self, value: Any) -> Any:
        """Convierte un valor de HA al tipo que espera la especificación."""
        if self.format == "bool":
            return bool(value)
        if self.format == "float":
            return float(value)
        if self.format in NUMERIC_FORMATS:
            return round(float(value))
        return str(value)


@dataclass
class MiotAction:
    siid: int
    aiid: int
    name: str
    description: str
    in_params: list[int]
    out_params: list[int]
    service_name: str = ""

    @property
    def platform(self) -> str | None:
        if self.in_params or self.name in DANGEROUS_ACTIONS:
            return None
        return "button"


@dataclass
class MiotService:
    siid: int
    name: str
    description: str
    properties: list[MiotProperty]
    actions: list[MiotAction]


@dataclass
class MiotSpec:
    urn: str
    description: str
    services: list[MiotService]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MiotSpec:
        services = []
        for s in data.get("services") or []:
            sname = _short(s.get("type", ""))
            props = [
                MiotProperty(
                    siid=s["iid"],
                    piid=p["iid"],
                    name=_short(p.get("type", "")),
                    description=p.get("description") or _short(p.get("type", "")),
                    format=p.get("format", ""),
                    access=list(p.get("access") or []),
                    unit=p.get("unit") if p.get("unit") not in (None, "none") else None,
                    value_range=p.get("value-range"),
                    value_list=list(p.get("value-list") or []),
                    service_name=sname,
                )
                for p in s.get("properties") or []
            ]
            actions = [
                MiotAction(
                    siid=s["iid"],
                    aiid=a["iid"],
                    name=_short(a.get("type", "")),
                    description=a.get("description") or _short(a.get("type", "")),
                    in_params=list(a.get("in") or []),
                    out_params=list(a.get("out") or []),
                    service_name=sname,
                )
                for a in s.get("actions") or []
            ]
            services.append(
                MiotService(
                    siid=s["iid"],
                    name=sname,
                    description=s.get("description") or sname,
                    properties=props,
                    actions=actions,
                )
            )
        return cls(
            urn=data.get("type", ""), description=data.get("description", ""), services=services
        )

    def service(self, name: str) -> MiotService | None:
        return next((s for s in self.services if s.name == name), None)

    def property(self, service: str, name: str) -> MiotProperty | None:
        srv = self.service(service)
        if not srv:
            return None
        return next((p for p in srv.properties if p.name == name), None)

    def action(self, service: str, name: str) -> MiotAction | None:
        srv = self.service(service)
        if not srv:
            return None
        return next((a for a in srv.actions if a.name == name), None)

    def entity_properties(self) -> list[MiotProperty]:
        return [
            p
            for s in self.services
            if s.name not in IGNORED_SERVICES
            for p in s.properties
            if p.platform
        ]

    def entity_actions(self) -> list[MiotAction]:
        return [
            a
            for s in self.services
            if s.name not in IGNORED_SERVICES
            for a in s.actions
            if a.platform
        ]

    def readable_properties(self) -> list[MiotProperty]:
        return [p for p in self.entity_properties() if p.readable]


class MiotSpecClient:
    """Descarga especificaciones. La caché persistente la gestiona la integración."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session

    async def _get_json(self, path: str) -> dict[str, Any]:
        last_err: Exception | None = None
        for host in SPEC_HOSTS:
            try:
                async with self._session.get(f"{host}{path}", timeout=TIMEOUT) as resp:
                    if resp.status == 200:
                        return await resp.json(content_type=None)
                    last_err = XiaomiConnectionError(f"{host}: HTTP {resp.status}")
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                last_err = err
        raise XiaomiConnectionError(f"No se pudo descargar la especificación: {last_err}")

    async def get_spec_dict(self, urn: str) -> dict[str, Any]:
        return await self._get_json(f"/miot-spec-v2/instance?type={urn}")

    async def find_urn(self, model: str) -> str | None:
        """Busca la URN publicada más reciente de un modelo (descarga el índice completo)."""
        data = await self._get_json("/miot-spec-v2/instances?status=all")
        best: dict[str, Any] | None = None
        for inst in data.get("instances") or []:
            if inst.get("model") != model:
                continue
            if best is None or (
                (inst.get("status") == "released", inst.get("version", 0))
                > (best.get("status") == "released", best.get("version", 0))
            ):
                best = inst
        return best.get("type") if best else None
