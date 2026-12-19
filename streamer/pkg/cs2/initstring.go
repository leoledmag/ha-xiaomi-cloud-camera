// Package cs2 implements the parts of the CS2 Network PPPP/PPCS protocol needed to reach a
// Xiaomi camera from outside its network (through the CS2 servers).
//
// The algorithms and message layouts were obtained by analysing libPPCS_API.so from the
// official Xiaomi Home app (see docs/cs2-protocol.md). The DRW data layer in conn.go is adapted
// from go2rtc (MIT).
package cs2

import (
	"errors"
	"net"
	"strings"
)

// decodeTable is the 54-byte table that PPPP_DecodeString uses (libPPCS_API.so offset 0x109fd).
var decodeTable = [54]byte{
	0x49, 0x59, 0x43, 0x3d, 0xb5, 0xbf, 0x6d, 0xa3, 0x47, 0x53, 0x4f, 0x61, 0x65, 0xe3,
	0x71, 0xe9, 0x67, 0x7f, 0x02, 0x03, 0x0b, 0xad, 0xb3, 0x89, 0x2b, 0x2f, 0x35, 0xc1,
	0x6b, 0x8b, 0x95, 0x97, 0x11, 0xe5, 0xa7, 0x0d, 0xef, 0xf1, 0x05, 0x07, 0x83, 0xfb,
	0x9d, 0x3b, 0xc5, 0xc7, 0x13, 0x17, 0x1d, 0x1f, 0x25, 0x29, 0xd3, 0xdf,
}

// DecodeString is PPPP_DecodeString: it decodes the server part of an init string (the text
// before ':'). Each output byte takes two input letters.
func DecodeString(s string) ([]byte, error) {
	if i := strings.IndexByte(s, ':'); i >= 0 {
		s = s[:i]
	}
	if len(s)%2 != 0 {
		return nil, errors.New("cs2: init string has an odd length")
	}
	out := make([]byte, len(s)/2)
	for i := range out {
		x := byte(0x39)
		for j := 0; j < i; j++ {
			x ^= out[j]
		}
		c := (s[2*i] << 4) + s[2*i+1] + 0xAF
		out[i] = decodeTable[i%len(decodeTable)] ^ x ^ c
	}
	return out, nil
}

// InitString is a decoded init string: the CS2 server addresses and the optional crypt key
// (the text after ':').
type InitString struct {
	Servers []net.IP
	Key     string
}

// ParseInitString decodes the init_string that the Xiaomi cloud returns with the vendor
// parameters of a CS2 camera.
func ParseInitString(s string) (*InitString, error) {
	raw, err := DecodeString(s)
	if err != nil {
		return nil, err
	}
	res := &InitString{}
	if i := strings.IndexByte(s, ':'); i >= 0 {
		res.Key = s[i+1:]
	}
	for _, part := range strings.Split(strings.TrimRight(string(raw), "\x00"), ",") {
		part = strings.TrimSpace(part)
		if part == "" {
			continue
		}
		ip := net.ParseIP(part)
		if ip == nil {
			// Do not guess: a host name or garbage means the decoder is wrong for this string.
			return nil, errors.New("cs2: init string does not decode to IP addresses")
		}
		res.Servers = append(res.Servers, ip)
	}
	if len(res.Servers) == 0 {
		return nil, errors.New("cs2: init string has no servers")
	}
	return res, nil
}
