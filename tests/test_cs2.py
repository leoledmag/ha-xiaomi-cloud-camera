"""Protocolo CS2 en Python: mismos vectores que los tests de Go (streamer/pkg/cs2)."""

from __future__ import annotations

import asyncio

import pytest

from custom_components.xiaomi_cloud_camera.api import cs2
from custom_components.xiaomi_cloud_camera.api.cs2 import (
    DID,
    Cipher,
    InitString,
    _Channel,
    decode_init_string,
    marshal_addr,
    packet,
    parse_packet,
    parse_relay_list,
    parse_rly_port_ack,
    parse_rly_to,
    rly_pkt,
    rly_req,
    unmarshal_addr,
)

REAL_RLY_TO = "0002a861ddcc072200000000000000005a370c1e"
REAL_LST_RESP = (
    "080000000002a861ddcc072200000000000000000002a86117bd062200000000000000000002a8619e335b22"
    "00000000000000000002a861ddcc072200000000000000000002a86117bd062200000000000000000002a861"
    "9e335b2200000000000000000002a861ddcc072200000000000000000002a86117bd06220000000000000000"
)


def test_init_string() -> None:
    s = "DRFTEOBOJWHSFQHQEVGNDQEXFRLZGKLUGSDUAIBXBOIULLKRDNAJDNOZHNKMJO:SECRETKEY"
    assert decode_init_string(s) == b"127.0.0.1,192.168.1.1,10.0.0.1,"
    init = InitString.parse(s)
    assert init.key == "SECRETKEY"
    assert init.servers == ["127.0.0.1", "192.168.1.1", "10.0.0.1"]
    with pytest.raises(ValueError):
        InitString.parse("ABCDEF")


def test_cipher() -> None:
    c = Cipher("SECRETKEY")
    total = sum(b"SECRETKEY") & 0xFF
    msg = packet(cs2.MSG_HELLO)
    enc = c.encrypt(msg)
    assert enc != msg
    assert enc[0] == cs2._CRYPT_TABLE[total] ^ 0xF1
    assert c.decrypt(enc) == msg
    long = bytes([0xF1, 0xD0, 0x00, 0x10, 1, 2, 3]) * 50
    assert c.decrypt(c.encrypt(long)) == long
    plain = Cipher("")
    assert not plain.enabled
    assert plain.encrypt(msg) == msg


def test_did() -> None:
    did = DID.parse("XMSYSGB-012345-ABCDE")
    assert did.to_bytes() == bytes.fromhex("584d5359534742000000303941424344450000") + b"\x00"
    assert did.masked == "XMSYSGB-******-*****"
    for bad in ("", "A-B-C", "ABCDEFGH-1-X", "A-1"):
        with pytest.raises(ValueError):
            DID.parse(bad)


def test_addr_and_packets() -> None:
    b = marshal_addr(("192.168.1.20", 32100))
    assert b.hex() == "0002647d1401a8c00000000000000000"
    assert unmarshal_addr(b) == ("192.168.1.20", 32100)
    did = DID.parse("ABC-000001-XYZ")
    msg, payload = parse_packet(cs2.p2p_req(did, ("10.0.0.2", 5000)))
    assert msg == cs2.MSG_P2P_REQ
    assert len(payload) == 36
    with pytest.raises(ValueError):
        parse_packet(bytes([0xF1, 0x41, 0, 20]))


def test_real_relay_payloads() -> None:
    assert parse_rly_to(bytes.fromhex(REAL_RLY_TO)) == (("34.7.204.221", 25000), 0x5A370C1E)
    relays = parse_relay_list(bytes.fromhex(REAL_LST_RESP))
    assert len(relays) == 8
    assert relays[:3] == [("34.7.204.221", 25000), ("34.6.189.23", 25000), ("34.91.51.158", 25000)]


def test_relay_messages() -> None:
    did = DID.parse("ABC-000001-XYZ")
    msg, payload = parse_packet(rly_pkt(0x5A370C1E, did))
    assert msg == cs2.MSG_RLY_PKT
    assert len(payload) == 28
    assert payload[:4].hex() == "5a370c1e"
    assert payload[4:24] == did.to_bytes()
    assert payload[24] == 0
    p = rly_req(did, ("34.7.204.221", 40001), 0x5A370C1E)
    assert len(p) == 44
    assert p[1] == cs2.MSG_RLY_REQ
    assert p[3] == 40
    assert p[4 + 20 : 4 + 36] == marshal_addr(("34.7.204.221", 40001))
    assert parse_rly_port_ack(bytes([0x5A, 0x37, 0x0C, 0x1E, 0x9C, 0x41, 0, 0])) == (
        0x5A370C1E,
        40001,
    )


def test_channel_reorders_and_splits() -> None:
    q: asyncio.Queue[bytes] = asyncio.Queue(10)
    ch = _Channel(q, 4)
    msg1 = (5).to_bytes(4, "big") + b"hello"
    msg2 = (3).to_bytes(4, "big") + b"abc"
    stream = msg1 + msg2
    parts = [stream[:3], stream[3:9], stream[9:]]
    assert ch.push_seq(2, parts[2])  # llega antes de tiempo: se guarda
    assert ch.push_seq(1, parts[1])
    assert q.empty()
    assert ch.push_seq(0, parts[0])
    assert q.get_nowait() == b"hello"
    assert q.get_nowait() == b"abc"
    assert ch.push_seq(1, b"x")  # repetido: se confirma y se ignora
    assert q.empty()
    small = _Channel(q, 0)
    assert not small.push_seq(5, b"x")  # sin hueco: no se confirma
