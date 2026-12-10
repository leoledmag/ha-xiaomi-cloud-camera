"""Cliente CS2 (PPPP) para conectar con la cámara por la nube: P2P directo o relay de Xiaomi.

Port a Python de ``streamer/pkg/cs2`` de este repositorio, que a su vez adapta partes de go2rtc
(https://github.com/AlexxIT/go2rtc, MIT, Copyright (c) 2022 Alexey Khit). El flujo de relay está
verificado con ``isa.camera.hlc7`` desde una red con NAT simétrico; ver ``docs/cs2-protocol.md``.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import logging
import socket
import time
from dataclasses import dataclass, field

_LOGGER = logging.getLogger(__name__)

SERVER_PORT = 32100

MSG_HELLO = 0x00
MSG_HELLO_ACK = 0x01
MSG_P2P_REQ = 0x20
MSG_P2P_REQ_ACK = 0x21
MSG_PUNCH_TO = 0x40
MSG_PUNCH_PKT = 0x41
MSG_P2P_RDY = 0x42
MSG_LST_REQ = 0x67
MSG_LST_REQ_ACK = 0x69
MSG_RLY_HELLO = 0x70
MSG_RLY_HELLO_ACK = 0x71
MSG_RLY_PORT = 0x72
MSG_RLY_PORT_ACK = 0x73
MSG_RLY_REQ = 0x80
MSG_RLY_REQ_ACK = 0x81
MSG_RLY_TO = 0x82
MSG_RLY_PKT = 0x83
MSG_RLY_RDY = 0x84
MSG_DRW = 0xD0
MSG_DRW_ACK = 0xD1
MSG_ALIVE = 0xE0
MSG_ALIVE_ACK = 0xE1
MSG_CLOSE = 0xF0

MAGIC = 0xF1
MAGIC_DRW = 0xD1

Addr = tuple[str, int]


class Cs2Error(Exception):
    """Error de conexión CS2."""


# ---------------------------------------------------------------- Mensajes


def packet(msg: int, payload: bytes = b"") -> bytes:
    return bytes((MAGIC, msg)) + len(payload).to_bytes(2, "big") + payload


def parse_packet(data: bytes) -> tuple[int, bytes]:
    if len(data) < 4 or data[0] != MAGIC:
        raise ValueError("no es un paquete PPPP")
    size = int.from_bytes(data[2:4], "big")
    if 4 + size > len(data):
        raise ValueError("paquete truncado")
    return data[1], data[4 : 4 + size]


@dataclass(frozen=True)
class DID:
    """Identificador CS2: ``PREFIJO-NÚMERO-COMPROBACIÓN``."""

    prefix: str
    serial: int
    check: str

    @classmethod
    def parse(cls, value: str) -> DID:
        parts = value.strip().split("-")
        if len(parts) != 3 or not parts[0] or not parts[2]:
            raise ValueError("el DID debe ser PREFIJO-NÚMERO-COMPROBACIÓN")
        if not parts[1].isdigit() or int(parts[1]) >= 1 << 32:
            raise ValueError("el número del DID no es válido")
        if len(parts[0]) > 7 or len(parts[2]) > 7:
            raise ValueError("prefijo o comprobación del DID demasiado largos")
        return cls(parts[0], int(parts[1]), parts[2])

    def to_bytes(self) -> bytes:
        out = bytearray(20)
        out[0 : len(self.prefix)] = self.prefix.encode()
        out[8:12] = self.serial.to_bytes(4, "big")
        out[12 : 12 + len(self.check)] = self.check.encode()
        return bytes(out)

    @property
    def masked(self) -> str:
        return f"{self.prefix}-******-{'*' * len(self.check)}"


def marshal_addr(addr: Addr) -> bytes:
    """Dirección PPPP: familia BE16, puerto LE16, IPv4 al revés, 8 ceros."""
    ip = ipaddress.IPv4Address(addr[0]).packed
    return b"\x00\x02" + addr[1].to_bytes(2, "little") + ip[::-1] + bytes(8)


def unmarshal_addr(data: bytes) -> Addr:
    if len(data) < 8:
        raise ValueError("dirección demasiado corta")
    return str(ipaddress.IPv4Address(data[4:8][::-1])), int.from_bytes(data[2:4], "little")


def p2p_req(did: DID, local: Addr) -> bytes:
    return packet(MSG_P2P_REQ, did.to_bytes() + marshal_addr(local))


def punch_pkt(did: DID) -> bytes:
    return packet(MSG_PUNCH_PKT, did.to_bytes())


def p2p_rdy(did: DID) -> bytes:
    return packet(MSG_P2P_RDY, did.to_bytes())


def rly_pkt(mark: int, did: DID) -> bytes:
    """RLY_PKT: mark BE32, DID (20), rol 0 (cliente) y 3 bytes de relleno."""
    return packet(MSG_RLY_PKT, mark.to_bytes(4, "big") + did.to_bytes() + bytes(4))


def rly_req(did: DID, relay: Addr, mark: int) -> bytes:
    return packet(MSG_RLY_REQ, did.to_bytes() + marshal_addr(relay) + mark.to_bytes(4, "big"))


def parse_rly_to(payload: bytes) -> tuple[Addr, int]:
    if len(payload) < 20:
        raise ValueError("RLY_TO demasiado corto")
    return unmarshal_addr(payload[:16]), int.from_bytes(payload[16:20], "big")


def parse_relay_list(payload: bytes) -> list[Addr]:
    if len(payload) < 4:
        return []
    out: list[Addr] = []
    for i in range(payload[0]):
        chunk = payload[4 + 16 * i : 4 + 16 * (i + 1)]
        if len(chunk) < 16:
            break
        out.append(unmarshal_addr(chunk))
    return out


def drw(channel: int, seq: int, body: bytes) -> bytes:
    """Mensaje DRW: canal, secuencia y cuerpo con su tamaño (BE32) delante."""
    return (
        bytes((MAGIC, MSG_DRW))
        + (8 + len(body)).to_bytes(2, "big")
        + bytes((MAGIC_DRW, channel))
        + seq.to_bytes(2, "big")
        + len(body).to_bytes(4, "big")
        + body
    )


def parse_rly_port_ack(payload: bytes) -> tuple[int, int]:
    if len(payload) < 6:
        raise ValueError("RLY_PORT_ACK demasiado corto")
    return int.from_bytes(payload[:4], "big"), int.from_bytes(payload[4:6], "big")


# ---------------------------------------------------------- Cadena de inicio

_DECODE_TABLE = bytes.fromhex(
    "4959433db5bf6da347534f6165e371e9677f02030badb3892b2f35c16b8b9597"
    "11e5a70deff1050783fb9d3bc5c713171d1f2529d3df"
)


def decode_init_string(value: str) -> bytes:
    value = value.split(":", 1)[0]
    if len(value) % 2:
        raise ValueError("la cadena de inicio tiene longitud impar")
    out = bytearray()
    for i in range(len(value) // 2):
        x = 0x39
        for b in out:
            x ^= b
        c = ((ord(value[2 * i]) << 4) + ord(value[2 * i + 1]) + 0xAF) & 0xFF
        out.append(_DECODE_TABLE[i % len(_DECODE_TABLE)] ^ x ^ c)
    return bytes(out)


@dataclass
class InitString:
    servers: list[str]
    key: str = ""

    @classmethod
    def parse(cls, value: str) -> InitString:
        raw = decode_init_string(value)
        key = value.split(":", 1)[1] if ":" in value else ""
        servers = []
        for part in raw.rstrip(b"\x00").decode("latin-1").split(","):
            part = part.strip()
            if not part:
                continue
            try:
                servers.append(str(ipaddress.IPv4Address(part)))
            except ValueError as err:
                raise ValueError("la cadena de inicio no contiene direcciones IP") from err
        if not servers:
            raise ValueError("la cadena de inicio no contiene servidores")
        return cls(servers, key)


# ------------------------------------------------------------------- Cifrado

_CRYPT_TABLE = bytes.fromhex(
    "7c9ce84a13dedcb22f2123e4307b3d8cbc0b270c3cf79ae7087196009785efc1"
    "1fc4dba1c2ebd901faba3b05b81587832872d18b5ad6da9358feaacc6e1bf0a3"
    "88ab43c00db545384f502266207f075b14981d9ba72ab9a8cbf1fc4947063eb1"
    "0e043a945eee541134dd4df9ecc7c9e3781a6f706ba4bda95dd5f8e5bb26af42"
    "37d8e1020aae5f1cc573094e6924906d12b319ad748a2940f52dbea559e0f479"
    "d24bce8982488425c6912ba2fb8fe9a6b09e3f65f603312eac0f952c5ced39b7"
    "336c567eb4a0fd7a815351868d9f77ff6a80dfe2bf10d775645776f355cdd0c8"
    "18e6364162cf99f2324c67606192cad3ea637d16b68ed46835c3529d46441e17"
)


class Cipher:
    """Ofuscación de PPPP con la clave de la cadena de inicio (si la hay)."""

    def __init__(self, key: str) -> None:
        key_b = key[:20].encode("latin-1")
        self.enabled = bool(key_b)
        k = [0, 0, 0, 0]
        for b in key_b:
            k[0] = (k[0] + b) & 0xFF
            k[1] = (k[1] - b) & 0xFF
            k[2] = (k[2] + b // 3) & 0xFF
            k[3] ^= b
        self.k = k

    def _mask(self, prev: int) -> int:
        return _CRYPT_TABLE[(self.k[prev & 3] + prev) & 0xFF]

    def encrypt(self, src: bytes) -> bytes:
        if not self.enabled or not src:
            return bytes(src)
        dst = bytearray(len(src))
        dst[0] = _CRYPT_TABLE[self.k[0]] ^ src[0]
        for i in range(1, len(src)):
            dst[i] = self._mask(dst[i - 1]) ^ src[i]
        return bytes(dst)

    def decrypt(self, src: bytes) -> bytes:
        if not self.enabled or not src:
            return bytes(src)
        dst = bytearray(len(src))
        dst[0] = _CRYPT_TABLE[self.k[0]] ^ src[0]
        for i in range(1, len(src)):
            dst[i] = self._mask(src[i - 1]) ^ src[i]
        return bytes(dst)


# --------------------------------------------------------- Canales de datos


class _Channel:
    """Reordena los DRW de un canal y separa los mensajes (tamaño BE32 + datos)."""

    def __init__(self, queue: asyncio.Queue[bytes], store: int) -> None:
        self.queue = queue
        self.store_size = store
        self.store: dict[int, bytes] = {}
        self.wait_seq = 0
        self.data = bytearray()
        self.size: int | None = None

    def _push(self, chunk: bytes) -> None:
        self.data += chunk
        while True:
            if self.size is None:
                if len(self.data) < 4:
                    return
                self.size = int.from_bytes(self.data[:4], "big")
                del self.data[:4]
            if self.size > len(self.data):
                return
            msg = bytes(self.data[: self.size])
            del self.data[: self.size]
            self.size = None
            with contextlib.suppress(asyncio.QueueFull):
                self.queue.put_nowait(msg)

    def push_seq(self, seq: int, chunk: bytes) -> bool:
        """Devuelve False si no se pudo guardar (no se confirma y la cámara lo reenvía)."""
        diff = (seq - self.wait_seq) & 0xFFFF
        if diff >= 0x8000:  # antiguo (repetido)
            return True
        if diff > 0:
            if seq not in self.store:
                if len(self.store) >= self.store_size:
                    return False
                self.store[seq] = bytes(chunk)
            return True
        while True:
            self._push(chunk)
            self.wait_seq = (self.wait_seq + 1) & 0xFFFF
            nxt = self.store.pop(self.wait_seq, None)
            if nxt is None:
                return True
            chunk = nxt


# --------------------------------------------------------------- Conexión


def mask_addr(addr: Addr | None) -> str:
    if addr is None:
        return "?"
    ip = ipaddress.IPv4Address(addr[0])
    if ip.is_private or ip.is_loopback:
        return f"{addr[0]}:{addr[1]}"
    return f"*.*.*.{addr[0].rsplit('.', 1)[1]}:{addr[1]}"


@dataclass
class _State:
    got_hello: bool = False
    server_enc: bool | None = None
    candidates: list[Addr] = field(default_factory=list)
    peer_enc: dict[Addr, bool] = field(default_factory=dict)
    wan_ports: set[int] = field(default_factory=set)
    rly_to: Addr | None = None
    rly_to_mark: int = 0
    relay_list: list[Addr] = field(default_factory=list)
    relay_ips: set[str] = field(default_factory=set)
    relay_host: Addr | None = None
    relay_port: Addr | None = None
    relay_port_mark: int = 0


class Cs2Connection(asyncio.DatagramProtocol):
    """Conexión UDP con la cámara. Usa :meth:`connect`."""

    def __init__(self, did: DID, init: InitString, port: int | None = None) -> None:
        self.did = did
        self.cipher = Cipher(init.key)
        port = port or SERVER_PORT
        self.servers: list[Addr] = [(ip, port) for ip in init.servers]
        self.transport: asyncio.DatagramTransport | None = None
        self.local: Addr = ("0.0.0.0", 0)
        self.st = _State()
        self.peer: Addr | None = None
        self.peer_encrypted = False
        self.protocol = ""
        self._ready: asyncio.Future[None] | None = None
        self._logged: set[str] = set()
        self.commands: asyncio.Queue[bytes] = asyncio.Queue(10)
        self.media: asyncio.Queue[bytes] = asyncio.Queue(100)
        self._channels = {
            0: _Channel(self.commands, 0),
            2: _Channel(self.media, 250),
            3: _Channel(self.media, 250),
        }
        self._seq0 = 0
        self._cmd_lock = asyncio.Lock()
        self._cmd_ack = asyncio.Event()
        self._last_ping = 0.0
        self.last_rx = 0.0
        self.closed = False

    # ------------------------------------------------------------ Apertura

    @classmethod
    async def connect(
        cls, did: DID, init: InitString, wait: float = 25, port: int | None = None
    ) -> Cs2Connection:
        loop = asyncio.get_running_loop()
        conn = cls(did, init, port)
        await loop.create_datagram_endpoint(lambda: conn, local_addr=("0.0.0.0", 0))
        conn._ready = loop.create_future()
        sender = asyncio.create_task(conn._sender())
        try:
            async with asyncio.timeout(wait):
                await conn._ready
        except TimeoutError as err:
            conn.close()
            raise Cs2Error(conn._timeout_reason()) from err
        except BaseException:
            conn.close()
            raise
        finally:
            sender.cancel()
        return conn

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]
        port = transport.get_extra_info("sockname")[1]
        ip = "0.0.0.0"
        with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(self.servers[0])
            ip = s.getsockname()[0]
        self.local = (ip, port)

    def connection_lost(self, exc: Exception | None) -> None:
        self.closed = True
        if self._ready and not self._ready.done():
            self._ready.set_exception(Cs2Error(f"socket cerrado: {exc}"))

    def error_received(self, exc: Exception) -> None:
        _LOGGER.debug("cs2: error UDP %s", exc)

    def _once(self, key: str) -> bool:
        if key in self._logged:
            return False
        self._logged.add(key)
        return True

    def _send(self, addr: Addr, pkt: bytes, enc: bool | None = None) -> None:
        if self.transport is None or self.closed:
            return
        if not self.cipher.enabled:
            self.transport.sendto(pkt, addr)
            return
        if enc is None or enc:
            self.transport.sendto(self.cipher.encrypt(pkt), addr)
        if enc is None or not enc:
            self.transport.sendto(pkt, addr)

    def _send_server(self, addr: Addr, pkt: bytes) -> None:
        self._send(addr, pkt, self.st.server_enc)

    def _punch(self, addr: Addr) -> None:
        self._send(addr, punch_pkt(self.did), self.st.peer_enc.get(addr))

    async def _sender(self) -> None:
        st = self.st
        i = 0
        while True:
            for s in self.servers:
                if not st.got_hello:
                    self._send_server(s, packet(MSG_HELLO))
                if st.got_hello or i >= 3:
                    self._send_server(s, p2p_req(self.did, self.local))
            for c in list(st.candidates):
                self._punch(c)
            if st.rly_to:
                self._send(st.rly_to, rly_pkt(st.rly_to_mark, self.did))
            if st.relay_port:
                for s in self.servers:
                    self._send_server(s, rly_req(self.did, st.relay_port, st.relay_port_mark))
                self._send(st.relay_port, rly_pkt(st.relay_port_mark, self.did))
            elif st.relay_host:
                self._send(st.relay_host, packet(MSG_RLY_PORT))
            else:
                for a in st.relay_list:
                    self._send(a, packet(MSG_RLY_HELLO))
            if not st.relay_list and st.candidates and i >= 3 and i % 2 == 1:
                for s in self.servers:
                    self._send_server(s, packet(MSG_LST_REQ, self.did.to_bytes()))
            i += 1
            await asyncio.sleep(1)

    def _timeout_reason(self) -> str:
        st = self.st
        if not st.got_hello:
            return "sin respuesta de los servidores CS2 (¿UDP 32100 bloqueado?)"
        if not st.candidates:
            return "los servidores no dieron la dirección de la cámara (¿cámara desconectada?)"
        nat = " (NAT simétrico)" if len(st.wan_ports) > 1 else ""
        if st.relay_port:
            relay = "puerto de relay obtenido pero sin RLY_RDY"
        elif st.relay_host:
            relay = "el relay no dio puerto"
        elif st.relay_list:
            relay = "ningún relay respondió"
        else:
            relay = "sin lista de relays"
        return f"falló el P2P directo{nat} y el relay: {relay}"

    def _ready_with(self, peer: Addr, enc: bool, protocol: str) -> None:
        if self._ready and not self._ready.done():
            self.peer, self.peer_encrypted, self.protocol = peer, enc, protocol
            self.last_rx = time.monotonic()
            _LOGGER.debug("cs2: %s conectado por %s", self.did.masked, protocol)
            self._ready.set_result(None)

    # ------------------------------------------------------------ Recepción

    def datagram_received(self, data: bytes, addr: Addr) -> None:  # type: ignore[override]
        addr = (addr[0], addr[1])
        if self.peer is not None:
            if addr == self.peer:
                if self.peer_encrypted:
                    data = self.cipher.decrypt(data)
                self._data_received(data)
            return
        enc = False
        if data[:1] != b"\xf1" and self.cipher.enabled:
            data, enc = self.cipher.decrypt(data), True
        try:
            msg, payload = parse_packet(data)
        except ValueError:
            return
        self._handshake(msg, payload, addr, enc)

    def _handshake(self, msg: int, payload: bytes, addr: Addr, enc: bool) -> None:
        st = self.st
        from_server = addr in self.servers
        from_relay = addr[0] in st.relay_ips
        if self._once(f"{msg} {addr}"):
            _LOGGER.debug("cs2: <- 0x%02X de %s", msg, mask_addr(addr))

        if msg == MSG_HELLO_ACK:
            st.got_hello, st.server_enc = True, enc
            with contextlib.suppress(ValueError):
                st.wan_ports.add(unmarshal_addr(payload)[1])
        elif msg == MSG_P2P_REQ_ACK:
            st.server_enc = enc
        elif msg == MSG_PUNCH_TO:
            try:
                cand = unmarshal_addr(payload)
            except ValueError:
                return
            if cand not in st.candidates:
                st.candidates.append(cand)
            self._punch(cand)
        elif msg == MSG_PUNCH_PKT and not from_server:
            st.peer_enc[addr] = enc
            self._send(addr, p2p_rdy(self.did), enc)
        elif msg == MSG_P2P_RDY and not from_server:
            self._send(addr, p2p_rdy(self.did), enc)
            self._ready_with(addr, enc, "p2p")
        elif msg == MSG_ALIVE:
            self._send(addr, packet(MSG_ALIVE_ACK), enc)
        elif msg == MSG_RLY_TO and from_server:
            try:
                relay, mark = parse_rly_to(payload)
            except ValueError:
                return
            if st.rly_to is None:
                st.rly_to, st.rly_to_mark = relay, mark
                st.relay_ips.add(relay[0])
                for _ in range(4):
                    self._send(relay, rly_pkt(mark, self.did), enc)
        elif msg == MSG_RLY_RDY and from_relay:
            if len(payload) >= 20 and payload[:20] != self.did.to_bytes():
                return
            self._ready_with(addr, enc, "relay")
        elif msg == MSG_LST_REQ_ACK and from_server:
            first = not st.relay_list
            for a in parse_relay_list(payload):
                if a not in st.relay_list:
                    st.relay_list.append(a)
                st.relay_ips.add(a[0])
            if first:
                for a in st.relay_list:
                    self._send(a, packet(MSG_RLY_HELLO), enc)
        elif msg == MSG_RLY_HELLO_ACK and from_relay:
            if st.relay_host is None:
                st.relay_host = addr
                self._send(addr, packet(MSG_RLY_PORT), enc)
        elif msg == MSG_RLY_PORT_ACK and from_relay:
            try:
                mark, port = parse_rly_port_ack(payload)
            except ValueError:
                return
            if st.relay_port is None:
                target = (addr[0], port)
                st.relay_port, st.relay_port_mark = target, mark
                for s in self.servers:
                    self._send_server(s, rly_req(self.did, target, mark))
                for _ in range(4):
                    self._send(target, rly_pkt(mark, self.did), enc)

    def _write(self, data: bytes) -> None:
        if self.transport is None or self.peer is None or self.closed:
            return
        if self.peer_encrypted:
            data = self.cipher.encrypt(data)
        self.transport.sendto(data, self.peer)

    def _data_received(self, data: bytes) -> None:
        if len(data) < 4 or data[0] != MAGIC:
            return
        self.last_rx = time.monotonic()
        msg = data[1]
        if msg == MSG_DRW and len(data) >= 8:
            ch = data[5]
            now = time.monotonic()
            if now - self._last_ping >= 1:
                self._write(packet(MSG_ALIVE))
                self._last_ping = now
            channel = self._channels.get(ch)
            stored = True
            if channel is not None:
                stored = channel.push_seq(int.from_bytes(data[6:8], "big"), data[8:])
            if stored:
                self._write(bytes((MAGIC, MSG_DRW_ACK, 0, 6, MAGIC_DRW, ch, 0, 1)) + data[6:8])
        elif msg == MSG_ALIVE:
            self._write(packet(MSG_ALIVE_ACK))
        elif msg == MSG_DRW_ACK:
            self._cmd_ack.set()
        elif msg == MSG_CLOSE:
            _LOGGER.debug("cs2: la cámara cerró la conexión")
            self.close(send=False)

    # --------------------------------------------------------- Comandos/datos

    async def write_command(self, cmd: int, data: bytes) -> None:
        """Comando por el canal 0; se repite hasta 4 veces si no llega DRW_ACK."""
        async with self._cmd_lock:
            req = self._command(cmd, data)
            for _ in range(4):
                self._cmd_ack.clear()
                self._write(req)
                try:
                    async with asyncio.timeout(1):
                        await self._cmd_ack.wait()
                except TimeoutError:
                    continue
                return
            raise Cs2Error(f"la cámara no confirmó el comando {cmd:#x}")

    def _command(self, cmd: int, data: bytes) -> bytes:
        req = drw(0, self._seq0, cmd.to_bytes(4, "big") + data)
        self._seq0 = (self._seq0 + 1) & 0xFFFF
        return req

    def send_command_nowait(self, cmd: int, data: bytes) -> None:
        """Comando sin esperar confirmación (por ejemplo, al cerrar)."""
        self._write(self._command(cmd, data))

    async def _get(self, queue: asyncio.Queue[bytes], wait: float) -> bytes:
        try:
            async with asyncio.timeout(wait):
                while True:
                    if self.closed and queue.empty():
                        raise Cs2Error("conexión cerrada")
                    try:
                        return await asyncio.wait_for(queue.get(), 1)
                    except TimeoutError:
                        continue
        except TimeoutError as err:
            raise Cs2Error("la cámara dejó de enviar datos") from err

    async def read_command(self, wait: float = 10) -> tuple[int, bytes]:
        data = await self._get(self.commands, wait)
        return int.from_bytes(data[:4], "little"), data[4:]

    async def read_media(self, wait: float = 15) -> bytes:
        return await self._get(self.media, wait)

    def close(self, send: bool = True) -> None:
        if self.closed:
            return
        if send:
            with contextlib.suppress(Exception):
                self._write(packet(MSG_CLOSE))
        self.closed = True
        if self.transport is not None:
            self.transport.close()
