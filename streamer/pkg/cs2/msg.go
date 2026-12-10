package cs2

import (
	"encoding/binary"
	"errors"
	"fmt"
	"net"
	"strconv"
	"strings"
)

// Message types (first header byte is always 0xF1). Confirmed from the Send_Pkt_* functions of
// libPPCS_API.so; see docs/cs2-protocol.md.
const (
	MsgHello       = 0x00
	MsgHelloAck    = 0x01
	MsgP2PReq      = 0x20
	MsgP2PReqAck   = 0x21
	MsgP2PReqDSK   = 0x26
	MsgPunchTo     = 0x40
	MsgPunchPkt    = 0x41
	MsgP2PRdy      = 0x42
	MsgListReq1    = 0x67
	MsgListReqAck  = 0x69
	MsgRlyHello    = 0x70
	MsgRlyHelloAck = 0x71
	MsgRlyPort     = 0x72
	MsgRlyPortAck  = 0x73
	MsgRlyReq      = 0x80
	MsgRlyReqAck   = 0x81
	MsgRlyTo       = 0x82
	MsgRlyPkt      = 0x83
	MsgRlyRdy      = 0x84
	MsgDRW         = 0xD0
	MsgDRWAck      = 0xD1
	MsgAlive       = 0xE0
	MsgAliveAck    = 0xE1
	MsgClose       = 0xF0
)

// MsgName returns a readable name for logs.
func MsgName(t byte) string {
	switch t {
	case MsgHello:
		return "HELLO"
	case MsgHelloAck:
		return "HELLO_ACK"
	case MsgP2PReq:
		return "P2P_REQ"
	case MsgP2PReqAck:
		return "P2P_REQ_ACK"
	case MsgP2PReqDSK:
		return "P2P_REQ_DSK"
	case MsgPunchTo:
		return "PUNCH_TO"
	case MsgPunchPkt:
		return "PUNCH_PKT"
	case MsgP2PRdy:
		return "P2P_RDY"
	case 0x43:
		return "P2P_RDY_TCP"
	case MsgListReq1:
		return "LST_REQ"
	case MsgListReqAck:
		return "LST_REQ_ACK"
	case MsgRlyHello:
		return "RLY_HELLO"
	case MsgRlyHelloAck:
		return "RLY_HELLO_ACK"
	case MsgRlyPort:
		return "RLY_PORT"
	case MsgRlyPortAck:
		return "RLY_PORT_ACK"
	case MsgRlyReq:
		return "RLY_REQ"
	case MsgRlyReqAck:
		return "RLY_REQ_ACK"
	case MsgRlyTo:
		return "RLY_TO"
	case MsgRlyPkt:
		return "RLY_PKT"
	case MsgRlyRdy:
		return "RLY_RDY"
	case MsgDRW:
		return "DRW"
	case MsgDRWAck:
		return "DRW_ACK"
	case MsgAlive:
		return "ALIVE"
	case MsgAliveAck:
		return "ALIVE_ACK"
	case MsgClose:
		return "CLOSE"
	}
	return fmt.Sprintf("0x%02X", t)
}

// Packet builds a message: F1, type, big-endian payload length, payload.
func Packet(t byte, payload []byte) []byte {
	b := make([]byte, 4+len(payload))
	b[0] = 0xF1
	b[1] = t
	binary.BigEndian.PutUint16(b[2:], uint16(len(payload)))
	copy(b[4:], payload)
	return b
}

// ParsePacket checks the header and returns the type and payload.
func ParsePacket(b []byte) (t byte, payload []byte, err error) {
	if len(b) < 4 || b[0] != 0xF1 {
		return 0, nil, errors.New("cs2: not a PPPP packet")
	}
	n := int(binary.BigEndian.Uint16(b[2:]))
	if 4+n > len(b) {
		return 0, nil, errors.New("cs2: truncated packet")
	}
	return b[1], b[4 : 4+n], nil
}

// DID is a CS2 device id, written as PREFIX-SERIAL-CHECK (for example ABCD-123456-EFGHI).
type DID struct {
	Prefix string
	Serial uint32
	Check  string
}

// ParseDID parses the text form of a DID.
func ParseDID(s string) (DID, error) {
	parts := strings.Split(strings.TrimSpace(s), "-")
	if len(parts) != 3 || parts[0] == "" || parts[2] == "" {
		return DID{}, errors.New("cs2: DID must look like PREFIX-NUMBER-CHECK")
	}
	n, err := strconv.ParseUint(parts[1], 10, 32)
	if err != nil {
		return DID{}, errors.New("cs2: DID serial is not a number")
	}
	if len(parts[0]) > 7 || len(parts[2]) > 7 {
		return DID{}, errors.New("cs2: DID prefix or check code too long")
	}
	return DID{Prefix: parts[0], Serial: uint32(n), Check: parts[2]}, nil
}

func (d DID) String() string {
	return fmt.Sprintf("%s-%06d-%s", d.Prefix, d.Serial, d.Check)
}

// Masked hides most of the DID for logs.
func (d DID) Masked() string {
	return fmt.Sprintf("%s-******-%s", d.Prefix, strings.Repeat("*", len(d.Check)))
}

// Bytes is the 20-byte wire form: prefix[8], serial uint32 BE, check[8].
func (d DID) Bytes() []byte {
	b := make([]byte, 20)
	copy(b[0:7], d.Prefix)
	binary.BigEndian.PutUint32(b[8:], d.Serial)
	copy(b[12:19], d.Check)
	return b
}

// MarshalAddr encodes an IPv4 address as PPPP sends it: family 2 (BE), port (LE),
// IPv4 bytes reversed, 8 zero bytes.
func MarshalAddr(a *net.UDPAddr) []byte {
	b := make([]byte, 16)
	binary.BigEndian.PutUint16(b[0:], 2)
	binary.LittleEndian.PutUint16(b[2:], uint16(a.Port))
	if ip := a.IP.To4(); ip != nil {
		b[4], b[5], b[6], b[7] = ip[3], ip[2], ip[1], ip[0]
	}
	return b
}

// UnmarshalAddr decodes a 16-byte PPPP address.
func UnmarshalAddr(b []byte) (*net.UDPAddr, error) {
	if len(b) < 8 {
		return nil, errors.New("cs2: address too short")
	}
	return &net.UDPAddr{
		IP:   net.IPv4(b[7], b[6], b[5], b[4]).To4(),
		Port: int(binary.LittleEndian.Uint16(b[2:])),
	}, nil
}

// P2PReq builds P2P_REQ: DID + local address.
func P2PReq(did DID, local *net.UDPAddr) []byte {
	return Packet(MsgP2PReq, append(did.Bytes(), MarshalAddr(local)...))
}

// PunchPkt builds PUNCH_PKT: DID.
func PunchPkt(did DID) []byte { return Packet(MsgPunchPkt, did.Bytes()) }

// P2PRdy builds P2P_RDY: DID.
func P2PRdy(did DID) []byte { return Packet(MsgP2PRdy, did.Bytes()) }

// RlyPkt builds RLY_PKT, sent to a relay after RLY_TO: mark (BE32), DID (20 bytes), role
// (0 = client, the value PPPP_Connect sets; the camera uses Listen), 3 bytes padding.
func RlyPkt(mark uint32, did DID) []byte {
	b := make([]byte, 28)
	binary.BigEndian.PutUint32(b, mark)
	copy(b[4:24], did.Bytes())
	b[24] = 0
	return Packet(MsgRlyPkt, b)
}

// ParseRlyTo decodes RLY_TO: relay address (16 bytes) and mark (BE32).
func ParseRlyTo(payload []byte) (*net.UDPAddr, uint32, error) {
	if len(payload) < 20 {
		return nil, 0, errors.New("cs2: RLY_TO too short")
	}
	addr, err := UnmarshalAddr(payload[:16])
	if err != nil {
		return nil, 0, err
	}
	return addr, binary.BigEndian.Uint32(payload[16:20]), nil
}

// ParseRelayList decodes LST_REQ_ACK: count (first byte) and 16-byte addresses.
func ParseRelayList(payload []byte) []*net.UDPAddr {
	if len(payload) < 4 {
		return nil
	}
	n := int(payload[0])
	var out []*net.UDPAddr
	for i := 0; i < n && 4+16*(i+1) <= len(payload); i++ {
		if a, err := UnmarshalAddr(payload[4+16*i : 4+16*(i+1)]); err == nil {
			out = append(out, a)
		}
	}
	return out
}

// RlyReq builds RLY_REQ, sent to the servers after RLY_PORT_ACK so that the camera joins the
// relay: DID (20), relay address with the port from RLY_PORT_ACK (16), mark (BE32). 40 bytes.
func RlyReq(did DID, relay *net.UDPAddr, mark uint32) []byte {
	b := append(did.Bytes(), MarshalAddr(relay)...)
	b = binary.BigEndian.AppendUint32(b, mark)
	return Packet(MsgRlyReq, b)
}

// ParseRlyPortAck decodes RLY_PORT_ACK: mark (BE32) and relay port (BE16).
func ParseRlyPortAck(payload []byte) (mark uint32, port int, err error) {
	if len(payload) < 6 {
		return 0, 0, errors.New("cs2: RLY_PORT_ACK too short")
	}
	return binary.BigEndian.Uint32(payload), int(binary.BigEndian.Uint16(payload[4:])), nil
}
