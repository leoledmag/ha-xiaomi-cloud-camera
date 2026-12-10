package cs2

import (
	"bytes"
	"encoding/hex"
	"net"
	"testing"
)

// Tables as hex dumps of libPPCS_API.so (arm64, Xiaomi Home 11.10.701).
const (
	decodeTableHex = "4959433db5bf6da347534f6165e371e9677f02030badb3892b2f35c16b8b959711e5a70deff1050783fb9d3bc5c713171d1f2529d3df"
	cryptTableHex  = "7c9ce84a13dedcb22f2123e4307b3d8cbc0b270c3cf79ae7087196009785efc11fc4dba1c2ebd901faba3b05b81587832872d18b5ad6da9358feaacc6e1bf0a388ab43c00db545384f502266207f075b14981d9ba72ab9a8cbf1fc4947063eb10e043a945eee541134dd4df9ecc7c9e3781a6f706ba4bda95dd5f8e5bb26af4237d8e1020aae5f1cc573094e6924906d12b319ad748a2940f52dbea559e0f479d24bce8982488425c6912ba2fb8fe9a6b09e3f65f603312eac0f952c5ced39b7336c567eb4a0fd7a815351868d9f77ff6a80dfe2bf10d775645776f355cdd0c818e6364162cf99f2324c67606192cad3ea637d16b68ed46835c3529d46441e17"
)

func TestTablesMatchBinary(t *testing.T) {
	if got := hex.EncodeToString(decodeTable[:]); got != decodeTableHex {
		t.Fatalf("decode table mismatch:\n%s\n%s", got, decodeTableHex)
	}
	if got := hex.EncodeToString(cryptTable[:]); got != cryptTableHex {
		t.Fatalf("crypt table mismatch:\n%s\n%s", got, cryptTableHex)
	}
}

// Public test vector from Wladimir Palant's PPPP research.
func TestParseInitString(t *testing.T) {
	s := "DRFTEOBOJWHSFQHQEVGNDQEXFRLZGKLUGSDUAIBXBOIULLKRDNAJDNOZHNKMJO:SECRETKEY"
	raw, err := DecodeString(s)
	if err != nil {
		t.Fatal(err)
	}
	if string(raw) != "127.0.0.1,192.168.1.1,10.0.0.1," {
		t.Fatalf("decoded %q", raw)
	}
	init, err := ParseInitString(s)
	if err != nil {
		t.Fatal(err)
	}
	if init.Key != "SECRETKEY" || len(init.Servers) != 3 || !init.Servers[1].Equal(net.IPv4(192, 168, 1, 1)) {
		t.Fatalf("parsed %+v", init)
	}
}

func TestParseInitStringRejectsGarbage(t *testing.T) {
	if _, err := ParseInitString("ABCDEF"); err == nil {
		t.Fatal("expected an error")
	}
}

func TestCipher(t *testing.T) {
	c := NewCipher("SECRETKEY")
	// Key schedule: sum, -sum, sum of b/3, xor (mod 256).
	var sum, third, x byte
	for _, b := range []byte("SECRETKEY") {
		sum += b
		third += b / 3
		x ^= b
	}
	if c.k != [4]byte{sum, -sum, third, x} {
		t.Fatalf("key schedule %v", c.k)
	}

	msg := Packet(MsgHello, nil)
	enc := c.Encrypt(msg)
	if bytes.Equal(enc, msg) {
		t.Fatal("encryption did nothing")
	}
	if enc[0] != cryptTable[sum]^0xF1 {
		t.Fatalf("first byte %02x", enc[0])
	}
	if !bytes.Equal(c.Decrypt(enc), msg) {
		t.Fatal("round trip failed")
	}

	long := bytes.Repeat([]byte{0xF1, 0xD0, 0x00, 0x10, 1, 2, 3}, 50)
	if !bytes.Equal(c.Decrypt(c.Encrypt(long)), long) {
		t.Fatal("long round trip failed")
	}

	plain := NewCipher("")
	if plain.Enabled() || !bytes.Equal(plain.Encrypt(msg), msg) {
		t.Fatal("empty key must not transform data")
	}
}

func TestDID(t *testing.T) {
	did, err := ParseDID("XMSYSGB-012345-ABCDE")
	if err != nil {
		t.Fatal(err)
	}
	b := did.Bytes()
	want, _ := hex.DecodeString("584d5359534742000000303941424344450000")
	want = append(want, 0)
	if !bytes.Equal(b, want) {
		t.Fatalf("got %x", b)
	}
	if did.String() != "XMSYSGB-012345-ABCDE" || did.Masked() != "XMSYSGB-******-*****" {
		t.Fatal(did.String(), did.Masked())
	}
	for _, bad := range []string{"", "A-B-C", "ABCDEFGH-1-X", "A-1"} {
		if _, err := ParseDID(bad); err == nil {
			t.Fatalf("%q should fail", bad)
		}
	}
}

func TestAddr(t *testing.T) {
	a := &net.UDPAddr{IP: net.IPv4(192, 168, 1, 20), Port: 32100}
	b := MarshalAddr(a)
	if hex.EncodeToString(b) != "0002647d1401a8c00000000000000000" {
		t.Fatalf("got %x", b)
	}
	back, err := UnmarshalAddr(b)
	if err != nil || back.String() != a.String() {
		t.Fatalf("got %v %v", back, err)
	}
}

func TestPackets(t *testing.T) {
	did, _ := ParseDID("ABC-000001-XYZ")
	p := P2PReq(did, &net.UDPAddr{IP: net.IPv4(10, 0, 0, 2), Port: 5000})
	typ, payload, err := ParsePacket(p)
	if err != nil || typ != MsgP2PReq || len(payload) != 36 || p[3] != 36 {
		t.Fatalf("P2P_REQ %x", p)
	}
	if typ, payload, _ = ParsePacket(PunchPkt(did)); typ != MsgPunchPkt || len(payload) != 20 {
		t.Fatal("PUNCH_PKT")
	}
	if _, _, err = ParsePacket([]byte{0xF1, 0x41, 0, 20}); err == nil {
		t.Fatal("truncated packet accepted")
	}
}

// Payloads captured from the real CS2 servers on the first test (isa.camera.hlc7). They only
// contain addresses of CS2 relay servers.
const (
	realRlyTo   = "0002a861ddcc072200000000000000005a370c1e"
	realLstResp = "080000000002a861ddcc072200000000000000000002a86117bd062200000000000000000002a8619e335b2200000000000000000002a861ddcc072200000000000000000002a86117bd062200000000000000000002a8619e335b2200000000000000000002a861ddcc072200000000000000000002a86117bd06220000000000000000"
)

func TestRealRelayPayloads(t *testing.T) {
	b, _ := hex.DecodeString(realRlyTo)
	addr, mark, err := ParseRlyTo(b)
	if err != nil || addr.String() != "34.7.204.221:25000" || mark != 0x5a370c1e {
		t.Fatalf("%v %x %v", addr, mark, err)
	}
	b, _ = hex.DecodeString(realLstResp)
	list := ParseRelayList(b)
	if len(list) != 8 || list[0].String() != "34.7.204.221:25000" || list[1].String() != "34.6.189.23:25000" || list[2].String() != "34.91.51.158:25000" {
		t.Fatalf("%v", list)
	}
}

func TestRlyPkt(t *testing.T) {
	did, _ := ParseDID("ABC-000001-XYZ")
	p := RlyPkt(0x5a370c1e, did)
	typ, payload, err := ParsePacket(p)
	if err != nil || typ != MsgRlyPkt || len(payload) != 28 {
		t.Fatalf("%x", p)
	}
	if hex.EncodeToString(payload[:4]) != "5a370c1e" || !bytes.Equal(payload[4:24], did.Bytes()) || payload[24] != 0 {
		t.Fatalf("%x", payload)
	}
}

func TestRlyReqAndPortAck(t *testing.T) {
	did, _ := ParseDID("ABC-000001-XYZ")
	relay := &net.UDPAddr{IP: net.IPv4(34, 7, 204, 221), Port: 40001}
	p := RlyReq(did, relay, 0x5a370c1e)
	if len(p) != 44 || p[1] != MsgRlyReq || p[3] != 40 {
		t.Fatalf("%x", p)
	}
	payload := p[4:]
	if !bytes.Equal(payload[:20], did.Bytes()) || !bytes.Equal(payload[20:36], MarshalAddr(relay)) || hex.EncodeToString(payload[36:]) != "5a370c1e" {
		t.Fatalf("%x", payload)
	}
	mark, port, err := ParseRlyPortAck([]byte{0x5a, 0x37, 0x0c, 0x1e, 0x9c, 0x41, 0, 0})
	if err != nil || mark != 0x5a370c1e || port != 40001 {
		t.Fatalf("%x %d %v", mark, port, err)
	}
}
