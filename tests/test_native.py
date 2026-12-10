"""Vídeo integrado: cifrado MISS, muxer MPEG-TS y una sesión completa contra una cámara falsa
que usa el mismo flujo de relay que la cámara real (LST_REQ, RLY_HELLO, RLY_PORT, RLY_PKT)."""

from __future__ import annotations

import asyncio
import io
import json
from fractions import Fraction
from typing import Any

import aiohttp
import pytest

from custom_components.xiaomi_cloud_camera.api import cs2, miss
from custom_components.xiaomi_cloud_camera.api.miss import (
    CODEC_H264,
    CODEC_H265,
    MissSession,
    UnsupportedCamera,
    Vendor,
    chacha20,
    shared_key,
)
from custom_components.xiaomi_cloud_camera.api.tsmux import TsMuxer, crc32_mpeg2
from custom_components.xiaomi_cloud_camera.native import NativeStreamServer

av = pytest.importorskip("av")

# Vectores generados con go2rtc pkg/xiaomi/crypto (NaCl box.Precompute + ChaCha20).
CLIENT_PRIV = bytes(range(1, 33)).hex()
DEVICE_PRIV = bytes(200 - i for i in range(32)).hex()
DEVICE_PUB = "8dafcfeeae9045ee9a78d78a99fcf32e7781e441eb073096c342b8e2dcc3b612"
SHARED = "9675937248a2e5e7b2652d6c537fd71ce10e21421ab30461afdc4d5fdc493e76"
PLAIN = b"hola camara xiaomi, esto es una prueba larga de chacha20 con mas de 64 bytes!!"
CIPHER = (
    "dc0487b3aa0d3b06b7465ccbebf73358d5826e14091024c7f44aec2aa42aef6cb93e2c7de967a744c3de8a9d"
    "9b11efc82a52ac08267475a61e01d08e86acec7106519943f19584eae6e61bc0bde0"
)


def test_crypto_matches_go() -> None:
    key = shared_key(DEVICE_PUB, CLIENT_PRIV)
    assert key.hex() == SHARED
    assert chacha20(PLAIN, bytes.fromhex("0102030405060708"), key).hex() == CIPHER
    assert miss.decode(miss.encode(PLAIN, key), key) == PLAIN


def test_vendor_parse() -> None:
    result = {
        "vendor": {"vendor": 4, "vendor_params": {"p2p_id": "A-1-B", "init_string": "XX"}},
        "public_key": "pk",
        "sign": "sg",
    }
    v = Vendor.from_result(result)
    assert (v.vendor, v.p2p_id, v.init_string, v.device_public, v.sign) == (
        4,
        "A-1-B",
        "XX",
        "pk",
        "sg",
    )
    with pytest.raises(miss.MissError):
        Vendor.from_result({"vendor": {}})


def test_crc32_mpeg2() -> None:
    assert crc32_mpeg2(b"123456789") == 0x0376E6E7


def encode_frames(codec: int, count: int = 30) -> list[bytes]:
    """Fotogramas Annex B reales, con parámetros en el primer fotograma clave."""
    name = "libx265" if codec == CODEC_H265 else "libx264"
    ctx = av.CodecContext.create(name, "w")
    ctx.width, ctx.height, ctx.pix_fmt = 320, 240, "yuv420p"
    ctx.time_base = Fraction(1, 15)
    ctx.framerate = Fraction(15, 1)
    ctx.options = (
        {"x265-params": "repeat-headers=1:log-level=none", "preset": "ultrafast"}
        if codec == CODEC_H265
        else {"preset": "ultrafast", "bf": "0"}
    )
    out: list[bytes] = []
    for i in range(count):
        frame = av.VideoFrame(320, 240, "yuv420p")
        for plane in frame.planes:
            plane.update(bytes([(i * 8) % 256]) * plane.buffer_size)
        frame.pts = i
        out += [bytes(p) for p in ctx.encode(frame)]
    out += [bytes(p) for p in ctx.encode(None)]
    return out


def demux(data: bytes) -> tuple[str, int]:
    with av.open(io.BytesIO(data), format="mpegts") as container:
        stream = container.streams.video[0]
        frames = sum(1 for _ in container.decode(stream))
        return stream.codec_context.name, frames


@pytest.mark.parametrize(("codec", "name"), [(CODEC_H265, "hevc"), (CODEC_H264, "h264")])
def test_tsmux_plays(codec: int, name: str) -> None:
    frames = encode_frames(codec)
    mux = TsMuxer()
    assert mux.write(codec, 0, b"\x00\x00\x01\x02basura") == b""  # espera a un fotograma clave
    data = b"".join(mux.write(codec, 1000 + i * 66, f) for i, f in enumerate(frames))
    assert len(data) % 188 == 0
    assert all(data[i] == 0x47 for i in range(0, len(data), 188))
    got_name, decoded = demux(data)
    assert got_name == name
    assert decoded == len(frames)


# ------------------------------------------------------------- Cámara falsa


def encode_init_string(servers: str) -> str:
    """Inverso de ``decode_init_string`` (solo para el test)."""
    raw = servers.encode()
    out = ""
    x = 0x39
    for i, b in enumerate(raw):
        c = b ^ cs2._DECODE_TABLE[i % len(cs2._DECODE_TABLE)] ^ x
        pair = next(
            chr(a) + chr(d)
            for a in range(65, 91)
            for d in range(65, 91)
            if ((a << 4) + d + 0xAF) & 0xFF == c
        )
        out += pair
        x ^= b
    return out


class FakeCamera:
    """Servidor CS2 + relay + cámara en 127.0.0.1. Solo responde por el relay (NAT simétrico)."""

    MARK = 0x5A370C1E

    def __init__(self, frames: list[bytes]) -> None:
        self.frames = frames
        self.did = cs2.DID.parse("ABC-000001-XYZ")
        self.key: bytes | None = None
        self.streaming = asyncio.Event()
        self.closed = asyncio.Event()
        self.transports: dict[str, asyncio.DatagramTransport] = {}
        self.ports: dict[str, int] = {}
        self.client: tuple[str, int] | None = None
        self.seq2 = 0
        self.task: asyncio.Task | None = None

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        for name in ("server", "relay", "data"):
            handler = getattr(self, f"on_{name}")

            class Proto(asyncio.DatagramProtocol):
                def datagram_received(self, data: bytes, addr: Any, h=handler) -> None:
                    h(data, addr)

            tr, _ = await loop.create_datagram_endpoint(Proto, local_addr=("127.0.0.1", 0))
            self.transports[name] = tr
            self.ports[name] = tr.get_extra_info("sockname")[1]

    def stop(self) -> None:
        if self.task:
            self.task.cancel()
        for tr in self.transports.values():
            tr.close()

    def send(self, name: str, data: bytes, addr: Any) -> None:
        self.transports[name].sendto(data, addr)

    def on_server(self, data: bytes, addr: Any) -> None:
        msg, _ = cs2.parse_packet(data)
        if msg == cs2.MSG_HELLO:
            self.send("server", cs2.packet(cs2.MSG_HELLO_ACK, cs2.marshal_addr(addr)), addr)
        elif msg == cs2.MSG_P2P_REQ:
            self.send("server", cs2.packet(cs2.MSG_P2P_REQ_ACK, bytes(4)), addr)
            # Dirección de la cámara a la que no se puede llegar (el P2P directo falla).
            self.send(
                "server", cs2.packet(cs2.MSG_PUNCH_TO, cs2.marshal_addr(("127.0.0.1", 9))), addr
            )
        elif msg == cs2.MSG_LST_REQ:
            relay = cs2.marshal_addr(("127.0.0.1", self.ports["relay"]))
            self.send("server", cs2.packet(cs2.MSG_LST_REQ_ACK, b"\x01\x00\x00\x00" + relay), addr)
        elif msg == cs2.MSG_RLY_REQ:
            self.send("server", cs2.packet(cs2.MSG_RLY_REQ_ACK, bytes(4)), addr)

    def on_relay(self, data: bytes, addr: Any) -> None:
        msg, _ = cs2.parse_packet(data)
        if msg == cs2.MSG_RLY_HELLO:
            self.send("relay", cs2.packet(cs2.MSG_RLY_HELLO_ACK), addr)
        elif msg == cs2.MSG_RLY_PORT:
            ack = self.MARK.to_bytes(4, "big") + self.ports["data"].to_bytes(2, "big") + bytes(2)
            self.send("relay", cs2.packet(cs2.MSG_RLY_PORT_ACK, ack), addr)

    def drw(self, ch: int, seq: int, body: bytes) -> bytes:
        return cs2.drw(ch, seq, body)

    @staticmethod
    def raw_drw(ch: int, seq: int, chunk: bytes) -> bytes:
        """DRW con un trozo del flujo del canal (el tamaño del mensaje va en el primer trozo)."""
        return (
            bytes((0xF1, 0xD0))
            + (4 + len(chunk)).to_bytes(2, "big")
            + bytes((0xD1, ch))
            + seq.to_bytes(2, "big")
            + chunk
        )

    def on_data(self, data: bytes, addr: Any) -> None:
        msg, payload = cs2.parse_packet(data)
        if msg == cs2.MSG_RLY_PKT and payload[:4] == self.MARK.to_bytes(4, "big"):
            self.client = addr
            self.send("data", cs2.packet(cs2.MSG_RLY_RDY, self.did.to_bytes()), addr)
        elif msg == cs2.MSG_DRW:
            ch, seq = data[5], data[6:8]
            self.send("data", bytes((0xF1, 0xD1, 0, 6, 0xD1, ch, 0, 1)) + seq, addr)
            body = data[12:]
            cmd = int.from_bytes(body[:4], "big")
            if cmd == 0x100:
                req = json.loads(body[4:])
                self.key = shared_key(req["public_key"], DEVICE_PRIV)
                reply = (0x101).to_bytes(4, "little") + b'{"result":"success"}'
                self.send("data", self.drw(0, 0, reply), addr)
            elif cmd == 0x1001 and self.key:
                inner = miss.decode(body[4:], self.key)
                if int.from_bytes(inner[:4], "big") == 0x102 and self.task is None:
                    self.task = asyncio.get_running_loop().create_task(self.stream(addr))
        elif msg == cs2.MSG_CLOSE:
            self.closed.set()

    async def stream(self, addr: Any) -> None:
        assert self.key
        self.streaming.set()
        while True:
            for i, frame in enumerate(self.frames):
                hdr = bytearray(32)
                hdr[4:8] = CODEC_H265.to_bytes(4, "little")
                hdr[8:12] = i.to_bytes(4, "little")
                hdr[16:24] = (5000 + self.seq2 * 66).to_bytes(8, "little")
                msg = bytes(hdr) + miss.encode(frame, self.key)
                body = len(msg).to_bytes(4, "big") + msg
                # Trozos de 1000 bytes como la cámara real.
                for pos in range(0, len(body), 1000):
                    self.send(
                        "data", self.raw_drw(2, self.seq2 & 0xFFFF, body[pos : pos + 1000]), addr
                    )
                    self.seq2 += 1
                await asyncio.sleep(0.01)


class FakeCloud:
    def __init__(self, init_string: str, vendor: int = 4) -> None:
        self.init_string = init_string
        self.vendor = vendor

    async def app_request(self, path: str, data: Any) -> Any:
        assert path == "/v2/device/miss_get_vendor"
        assert len(data["app_pubkey"]) == 64
        return {
            "vendor": {
                "vendor": self.vendor,
                "vendor_params": {"p2p_id": "ABC-000001-XYZ", "init_string": self.init_string},
            },
            "public_key": DEVICE_PUB,
            "sign": "firma",
        }


@pytest.fixture
async def camera(monkeypatch: pytest.MonkeyPatch, socket_enabled: Any):
    cam = FakeCamera(encode_frames(CODEC_H265, 15))
    await cam.start()
    monkeypatch.setattr(cs2, "SERVER_PORT", cam.ports["server"])
    yield cam
    cam.stop()


async def test_session_through_relay(camera: FakeCamera) -> None:
    cloud = FakeCloud(encode_init_string("127.0.0.1,"))
    session = await MissSession.open(cloud, "1022", "sd", wait=15)
    assert session.conn.protocol == "relay"
    pkt = await session.read_packet()
    assert pkt.codec == CODEC_H265
    assert pkt.payload == camera.frames[0]
    session.close()
    await asyncio.wait_for(camera.closed.wait(), 2)


async def test_unsupported_vendor() -> None:
    with pytest.raises(UnsupportedCamera):
        await MissSession.open(FakeCloud("", vendor=1), "1022")


async def test_native_server_serves_playable_ts(camera: FakeCamera) -> None:
    server = NativeStreamServer()
    await server.async_start()
    try:
        server.register("1022", FakeCloud(encode_init_string("127.0.0.1,")))
        url = server.url("1022", "sd")
        assert url.startswith("http://127.0.0.1:") and url.endswith("/1022/sd.ts")
        data = b""
        async with aiohttp.ClientSession() as http:
            async with http.get(url.replace("/1022/", "/9999/")) as resp:
                assert resp.status == 404
            async with http.get(url, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                assert resp.status == 200
                assert resp.headers["Content-Type"] == "video/mp2t"
                async for chunk in resp.content.iter_chunked(65536):
                    data += chunk
                    if len(data) > 188 * 200:
                        break
        await asyncio.wait_for(camera.closed.wait(), 5)  # al cerrar el cliente se cierra la cámara
        data = data[: len(data) // 188 * 188]
        name, decoded = demux(data)
        assert name == "hevc"
        assert decoded > 0
    finally:
        await server.async_stop()
