// Package miss is a minimal client for the Xiaomi MISS media protocol that runs on top of a CS2
// connection: authentication, start/stop of the stream, and media packets.
//
// Adapted from go2rtc pkg/xiaomi/miss/client.go (https://github.com/AlexxIT/go2rtc, commit
// 41e43dc), MIT License, Copyright (c) 2022 Alexey Khit. See NOTICE. Reduced to what the
// proof of concept needs, and taking an established connection instead of dialing.
package miss

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"

	"github.com/AlexxIT/go2rtc/pkg/xiaomi/crypto"
)

// Codec ids in the media packet header.
const (
	CodecH264 = 4
	CodecH265 = 5
	CodecPCM  = 1024
	CodecPCMU = 1026
	CodecPCMA = 1027
	CodecOPUS = 1032
)

const (
	cmdAuthReq    = 0x100
	cmdVideoStart = 0x102
	cmdVideoStop  = 0x103
	cmdEncoded    = 0x1001
	hdrSize       = 32
)

// Conn is the transport (cs2.Conn implements it).
type Conn interface {
	ReadCommand() (cmd uint32, data []byte, err error)
	WriteCommand(cmd uint32, data []byte) error
	ReadPacket() (hdr, payload []byte, err error)
	Close() error
}

// Client is an authenticated MISS session.
type Client struct {
	conn Conn
	key  []byte
}

// Keys are the values from /v2/device/miss_get_vendor and the local key pair (all hex).
type Keys struct {
	ClientPublic  string
	ClientPrivate string
	DevicePublic  string
	Sign          string
}

// Login authenticates on conn with the keys from the cloud.
func Login(conn Conn, k Keys) (*Client, error) {
	key, err := crypto.CalcSharedKey(k.DevicePublic, k.ClientPrivate)
	if err != nil {
		return nil, fmt.Errorf("miss: shared key: %w", err)
	}
	req := fmt.Sprintf(`{"public_key":"%s","sign":"%s","uuid":"","support_encrypt":0}`, k.ClientPublic, k.Sign)
	if err = conn.WriteCommand(cmdAuthReq, []byte(req)); err != nil {
		return nil, err
	}
	_, data, err := conn.ReadCommand()
	if err != nil {
		return nil, err
	}
	if !bytes.Contains(data, []byte(`"result":"success"`)) {
		return nil, errors.New("miss: authentication rejected by the camera")
	}
	return &Client{conn: conn, key: key}, nil
}

func (c *Client) writeEncoded(data []byte) error {
	data, err := crypto.Encode(data, c.key)
	if err != nil {
		return err
	}
	return c.conn.WriteCommand(cmdEncoded, data)
}

// StartMedia asks for video (quality "hd", "sd" or "auto") and optionally audio.
func (c *Client) StartMedia(quality string, audio bool) error {
	q := "2"
	switch quality {
	case "sd":
		q = "1"
	case "auto":
		q = "0"
	}
	a := 0
	if audio {
		a = 1
	}
	data := binary.BigEndian.AppendUint32(nil, cmdVideoStart)
	data = fmt.Appendf(data, `{"videoquality":%s,"enableaudio":%d}`, q, a)
	return c.writeEncoded(data)
}

// StopMedia stops the stream.
func (c *Client) StopMedia() error {
	return c.writeEncoded(binary.BigEndian.AppendUint32(nil, cmdVideoStop))
}

// Packet is one decrypted media frame.
type Packet struct {
	CodecID   uint32
	Sequence  uint32
	Flags     uint32
	Timestamp uint64 // ms
	Payload   []byte
}

// ReadPacket returns the next media packet.
func (c *Client) ReadPacket() (*Packet, error) {
	hdr, payload, err := c.conn.ReadPacket()
	if err != nil {
		return nil, fmt.Errorf("miss: read media: %w", err)
	}
	if len(hdr) < hdrSize {
		return nil, errors.New("miss: packet header too small")
	}
	payload, err = crypto.Decode(payload, c.key)
	if err != nil {
		return nil, err
	}
	return &Packet{
		CodecID:   binary.LittleEndian.Uint32(hdr[4:]),
		Sequence:  binary.LittleEndian.Uint32(hdr[8:]),
		Flags:     binary.LittleEndian.Uint32(hdr[12:]),
		Timestamp: binary.LittleEndian.Uint64(hdr[16:]),
		Payload:   payload,
	}, nil
}

// Close closes the transport.
func (c *Client) Close() error { return c.conn.Close() }
