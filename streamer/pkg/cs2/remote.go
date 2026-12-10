package cs2

import (
	"context"
	"encoding/hex"
	"errors"
	"fmt"
	"net"
	"sync"
	"time"
)

// Logf receives protocol logs. The default discards them. Callers must not log secrets; this
// package masks the DID and peer addresses itself.
var Logf = func(format string, args ...any) {}

// ServerPort is the UDP port of the CS2 servers listed in the init string.
const ServerPort = 32100

// RemoteOptions configures DialRemote.
type RemoteOptions struct {
	DID  DID
	Init *InitString
	// Timeout for the whole handshake. Default 20 s.
	Timeout time.Duration
	// Port of the servers. Default ServerPort (tests use another one).
	Port int
}

// DialRemote connects to a camera through the CS2 servers (UDP hole punching), the path the
// Xiaomi app uses when the phone is not on the camera's network.
//
// Hole punching is tried first; after a few seconds it asks for a relay (LST_REQ), and follows
// the RLY_TO the servers send (RLY_PKT to the relay, then RLY_RDY). Status: the server part is
// verified with the real servers; the relay answer and the video through it are not yet.
func DialRemote(ctx context.Context, opts RemoteOptions) (*Conn, error) {
	if opts.Init == nil || len(opts.Init.Servers) == 0 {
		return nil, errors.New("cs2: no servers")
	}
	timeout := opts.Timeout
	if timeout == 0 {
		timeout = 20 * time.Second
	}
	ctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()

	sock, err := net.ListenUDP("udp4", nil)
	if err != nil {
		return nil, err
	}
	h := &handshaker{
		sock:   sock,
		did:    opts.DID,
		cipher: NewCipher(opts.Init.Key),
		local:  localAddr(opts.Init.Servers[0], sock),
	}
	port := opts.Port
	if port == 0 {
		port = ServerPort
	}
	for _, ip := range opts.Init.Servers {
		h.servers = append(h.servers, &net.UDPAddr{IP: ip.To4(), Port: port})
	}

	peer, err := h.run(ctx)
	if err != nil {
		_ = sock.Close()
		return nil, err
	}
	return NewConn(peer), nil
}

type handshaker struct {
	sock    *net.UDPConn
	did     DID
	cipher  *Cipher
	local   *net.UDPAddr
	servers []*net.UDPAddr

	mu         sync.Mutex
	gotHello   bool
	serverEnc  *bool // nil = unknown
	candidates []*net.UDPAddr
	peerEnc    map[string]bool
	wanPorts   map[int]bool
	relayAddr  *net.UDPAddr // from RLY_TO
	relayMark  uint32

	// Client-initiated relay (what PPPP_Connect does): RLY_HELLO to the relays in the list,
	// RLY_PORT to the first that answers, then RLY_REQ to the servers with the port and mark.
	relayList  []*net.UDPAddr
	relayIPs   map[string]bool
	relayHost  *net.UDPAddr // relay that answered RLY_HELLO_ACK
	relayPort  *net.UDPAddr // relay host with the port from RLY_PORT_ACK
	relayPMark uint32
	logged     map[string]bool
	relays     int
}

// once reports true the first time key is seen (to avoid repeating the same log line).
func (h *handshaker) once(key string) bool {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.logged[key] {
		return false
	}
	h.logged[key] = true
	return true
}

func (h *handshaker) run(ctx context.Context) (*peerConn, error) {
	h.peerEnc = map[string]bool{}
	h.wanPorts = map[int]bool{}
	h.logged = map[string]bool{}
	h.relayIPs = map[string]bool{}
	Logf("cs2: connecting to %s through %d servers (crypt key: %v)",
		h.did.Masked(), len(h.servers), h.cipher.Enabled())

	done := make(chan struct{})
	defer close(done)
	go h.sender(done)

	stop := context.AfterFunc(ctx, func() { _ = h.sock.SetReadDeadline(time.Now()) })
	defer stop()

	buf := make([]byte, 2048)
	for {
		n, from, err := h.sock.ReadFromUDP(buf)
		if err != nil {
			if ctx.Err() != nil {
				return nil, h.timeoutError()
			}
			return nil, err
		}
		raw := buf[:n]
		enc := false
		if raw[0] != 0xF1 && h.cipher.Enabled() {
			raw = h.cipher.Decrypt(raw)
			enc = true
		}
		typ, payload, err := ParsePacket(raw)
		if err != nil {
			Logf("cs2: ignoring %d undecodable bytes from %s", n, maskAddr(from))
			continue
		}

		fromServer := h.isServer(from)
		h.mu.Lock()
		fromRelay := h.relayIPs[from.IP.String()]
		h.mu.Unlock()
		if h.once(fmt.Sprintf("%d %s", typ, from)) {
			Logf("cs2: <- %s from %s (%d bytes, encrypted %v)", MsgName(typ), h.who(from, fromServer), len(payload), enc)
		}

		switch typ {
		case MsgHelloAck:
			h.mu.Lock()
			h.gotHello = true
			h.serverEnc = &enc
			h.mu.Unlock()
			if wan, err := UnmarshalAddr(payload); err == nil {
				h.mu.Lock()
				h.wanPorts[wan.Port] = true
				h.mu.Unlock()
				Logf("cs2: public address seen by the server: %s", maskAddr(wan))
			}
		case MsgP2PReqAck:
			h.mu.Lock()
			h.serverEnc = &enc
			h.mu.Unlock()
			if h.once("p2preqack " + hex.EncodeToString(payload)) {
				Logf("cs2: P2P_REQ_ACK payload %s", hex.EncodeToString(payload))
			}
		case MsgPunchTo:
			addr, err := UnmarshalAddr(payload)
			if err != nil {
				continue
			}
			h.mu.Lock()
			if !containsAddr(h.candidates, addr) {
				h.candidates = append(h.candidates, addr)
				Logf("cs2: candidate address for the camera: %s", maskAddr(addr))
			}
			h.mu.Unlock()
			h.punch(addr)
		case MsgPunchPkt:
			if fromServer {
				continue
			}
			h.mu.Lock()
			h.peerEnc[from.String()] = enc
			h.mu.Unlock()
			// The camera reached us: confirm, and keep confirming until it answers P2P_RDY.
			h.sendTo(from, P2PRdy(h.did), &enc)
		case MsgP2PRdy:
			if fromServer {
				continue
			}
			h.sendTo(from, P2PRdy(h.did), &enc)
			Logf("cs2: P2P connection ready with %s", maskAddr(from))
			return &peerConn{UDPConn: h.sock, addr: from, cipher: h.cipher, encrypt: enc}, nil
		case MsgAlive:
			h.sendTo(from, Packet(MsgAliveAck, nil), &enc)
		case MsgRlyTo:
			if !fromServer {
				continue
			}
			addr, mark, err := ParseRlyTo(payload)
			if err != nil {
				continue
			}
			h.mu.Lock()
			isNew := h.relayAddr == nil
			if isNew {
				h.relayAddr, h.relayMark = addr, mark
				h.relayIPs[addr.IP.String()] = true
			}
			h.mu.Unlock()
			if isNew {
				Logf("cs2: server assigned relay %s, sending RLY_PKT", addr)
				// The library sends it four times in a row.
				for i := 0; i < 4; i++ {
					h.sendTo(addr, RlyPkt(mark, h.did), &enc)
				}
			}
		case MsgRlyRdy:
			if !fromRelay {
				Logf("cs2: RLY_RDY from an unknown address %s, ignored", maskAddr(from))
				continue
			}
			if len(payload) >= 20 && string(payload[:20]) != string(h.did.Bytes()) {
				Logf("cs2: RLY_RDY for another DID, ignored")
				continue
			}
			Logf("cs2: relay connection ready through %s", from)
			return &peerConn{UDPConn: h.sock, addr: from, cipher: h.cipher, encrypt: enc}, nil
		case MsgListReqAck:
			// Relay list (layout not confirmed yet): log it whole so the relay can be built from
			// real data. It holds addresses of CS2 relay servers, not of the user.
			h.mu.Lock()
			h.relays++
			h.mu.Unlock()
			if !fromServer {
				continue
			}
			list := ParseRelayList(payload)
			h.mu.Lock()
			first := len(h.relayList) == 0
			for _, a := range list {
				if !containsAddr(h.relayList, a) {
					h.relayList = append(h.relayList, a)
				}
				h.relayIPs[a.IP.String()] = true
			}
			relays := append([]*net.UDPAddr(nil), h.relayList...)
			h.mu.Unlock()
			if first && len(relays) > 0 {
				Logf("cs2: relay list %v; sending RLY_HELLO", relays)
				for _, a := range relays {
					h.sendTo(a, Packet(MsgRlyHello, nil), &enc)
				}
			}
		case MsgRlyHelloAck:
			if !fromRelay {
				continue
			}
			h.mu.Lock()
			chosen := h.relayHost == nil
			if chosen {
				h.relayHost = from
			}
			h.mu.Unlock()
			if chosen {
				Logf("cs2: relay %s answered; sending RLY_PORT", from)
				h.sendTo(from, Packet(MsgRlyPort, nil), &enc)
			}
		case MsgRlyPortAck:
			mark, port, err := ParseRlyPortAck(payload)
			if !fromRelay || err != nil {
				continue
			}
			target := &net.UDPAddr{IP: from.IP, Port: port}
			h.mu.Lock()
			isNew := h.relayPort == nil
			if isNew {
				h.relayPort, h.relayPMark = target, mark
			}
			h.mu.Unlock()
			if isNew {
				Logf("cs2: relay gave port %d (mark %08x); sending RLY_REQ to the servers and RLY_PKT to that port", port, mark)
				for _, s := range h.servers {
					h.sendServer(s, RlyReq(h.did, target, mark))
				}
				// Not seen in the library's client path, but harmless: it opens our NAT towards
				// the new relay port (needed behind symmetric NAT) and lets the relay pair us by mark.
				for i := 0; i < 4; i++ {
					h.sendTo(target, RlyPkt(mark, h.did), &enc)
				}
			}
		case MsgRlyReqAck:
			if h.once("rlyreqack " + hex.EncodeToString(payload)) {
				Logf("cs2: RLY_REQ_ACK payload %s", hex.EncodeToString(payload))
			}
		default:
			if fromServer && h.once(fmt.Sprintf("raw %d", typ)) {
				Logf("cs2: server message %s payload: %s", MsgName(typ), hex.EncodeToString(payload))
			}
		}
	}
}

func (h *handshaker) timeoutError() error {
	h.mu.Lock()
	defer h.mu.Unlock()
	switch {
	case !h.gotHello:
		return errors.New("cs2: no answer from the CS2 servers (UDP 32100 blocked, or wrong init string / crypt key)")
	case len(h.candidates) == 0:
		return errors.New("cs2: the servers did not give the camera address (camera offline, wrong DID, or the request needs a DSK/licence)")
	default:
		nat := ""
		if len(h.wanPorts) > 1 {
			nat = fmt.Sprintf("; your network looks like symmetric NAT (%d different public ports seen by the servers), which blocks direct P2P", len(h.wanPorts))
		}
		var relay string
		switch {
		case h.relayPort != nil:
			relay = "relay port " + h.relayPort.String() + " obtained and RLY_REQ sent, but no RLY_RDY"
		case h.relayHost != nil:
			relay = "relay " + h.relayHost.String() + " answered RLY_HELLO but not RLY_PORT"
		case len(h.relayList) > 0:
			relay = fmt.Sprintf("none of the %d relays answered RLY_HELLO", len(h.relayList))
		default:
			relay = "no relay list"
		}
		if h.relayAddr != nil {
			relay += "; RLY_TO relay " + h.relayAddr.String() + " did not answer RLY_RDY"
		}
		return fmt.Errorf("cs2: no connection: hole punching failed with %d candidate addresses (%d relay-list answers%s); %s",
			len(h.candidates), h.relays, nat, relay)
	}
}

// sender repeats the requests once a second until the handshake ends.
func (h *handshaker) sender(done <-chan struct{}) {
	tick := time.NewTicker(time.Second)
	defer tick.Stop()
	for i := 0; ; i++ {
		h.mu.Lock()
		gotHello := h.gotHello
		cands := append([]*net.UDPAddr(nil), h.candidates...)
		h.mu.Unlock()

		for _, s := range h.servers {
			if !gotHello {
				h.sendServer(s, Packet(MsgHello, nil))
			}
			if gotHello || i >= 3 {
				h.sendServer(s, P2PReq(h.did, h.local))
			}
		}
		for _, c := range cands {
			h.punch(c)
		}
		// If punching has not worked after a few seconds, ask for a relay: the servers answer
		// with the relay list and RLY_TO (relay address and mark).
		h.mu.Lock()
		relay, mark := h.relayAddr, h.relayMark
		list, host, port, pmark := append([]*net.UDPAddr(nil), h.relayList...), h.relayHost, h.relayPort, h.relayPMark
		h.mu.Unlock()
		if relay != nil {
			h.sendTo(relay, RlyPkt(mark, h.did), nil)
		}
		switch {
		case port != nil:
			for _, s := range h.servers {
				h.sendServer(s, RlyReq(h.did, port, pmark))
			}
			h.sendTo(port, RlyPkt(pmark, h.did), nil)
		case host != nil:
			h.sendTo(host, Packet(MsgRlyPort, nil), nil)
		case len(list) > 0:
			for _, a := range list {
				h.sendTo(a, Packet(MsgRlyHello, nil), nil)
			}
		}
		if len(list) == 0 && len(cands) > 0 && i >= 3 && i%2 == 1 {
			for _, s := range h.servers {
				h.sendServer(s, Packet(MsgListReq1, h.did.Bytes()))
			}
		}

		select {
		case <-done:
			return
		case <-tick.C:
		}
	}
}

func (h *handshaker) punch(addr *net.UDPAddr) {
	h.mu.Lock()
	enc, known := h.peerEnc[addr.String()]
	h.mu.Unlock()
	if known {
		h.sendTo(addr, PunchPkt(h.did), &enc)
	} else {
		h.sendTo(addr, PunchPkt(h.did), nil)
	}
}

func (h *handshaker) sendServer(addr *net.UDPAddr, pkt []byte) {
	h.mu.Lock()
	enc := h.serverEnc
	h.mu.Unlock()
	h.sendTo(addr, pkt, enc)
}

// sendTo sends pkt encrypted, plain, or (enc == nil, mode still unknown) both ways.
func (h *handshaker) sendTo(addr *net.UDPAddr, pkt []byte, enc *bool) {
	if !h.cipher.Enabled() {
		_, _ = h.sock.WriteToUDP(pkt, addr)
		return
	}
	if enc == nil || *enc {
		_, _ = h.sock.WriteToUDP(h.cipher.Encrypt(pkt), addr)
	}
	if enc == nil || !*enc {
		_, _ = h.sock.WriteToUDP(pkt, addr)
	}
}

func (h *handshaker) isServer(a *net.UDPAddr) bool {
	for _, s := range h.servers {
		if s.IP.Equal(a.IP) && s.Port == a.Port {
			return true
		}
	}
	return false
}

func (h *handshaker) who(a *net.UDPAddr, server bool) string {
	if server {
		return "server " + a.IP.String()
	}
	h.mu.Lock()
	relay := h.relayIPs[a.IP.String()]
	h.mu.Unlock()
	if relay {
		return "relay " + a.String()
	}
	return "peer " + maskAddr(a)
}

// peerConn is the UDP socket bound to the camera address, with the packet cipher applied.
type peerConn struct {
	*net.UDPConn
	addr    *net.UDPAddr
	cipher  *Cipher
	encrypt bool
}

func (c *peerConn) Read(b []byte) (int, error) {
	buf := make([]byte, len(b))
	for {
		n, from, err := c.UDPConn.ReadFromUDP(buf)
		if err != nil {
			return 0, err
		}
		if !from.IP.Equal(c.addr.IP) || from.Port != c.addr.Port {
			continue // server keep-alives and stray packets
		}
		data := buf[:n]
		if c.encrypt {
			data = c.cipher.Decrypt(data)
		}
		return copy(b, data), nil
	}
}

func (c *peerConn) Write(b []byte) (int, error) {
	if c.encrypt {
		b = c.cipher.Encrypt(b)
	}
	return c.UDPConn.WriteToUDP(b, c.addr)
}

func (c *peerConn) RemoteAddr() net.Addr { return c.addr }

func localAddr(server net.IP, sock *net.UDPConn) *net.UDPAddr {
	port := sock.LocalAddr().(*net.UDPAddr).Port
	ip := net.IPv4zero
	// Learn which local IP routes to the servers (no packet is sent).
	if c, err := net.Dial("udp4", net.JoinHostPort(server.String(), "32100")); err == nil {
		ip = c.LocalAddr().(*net.UDPAddr).IP
		_ = c.Close()
	}
	return &net.UDPAddr{IP: ip, Port: port}
}

func containsAddr(list []*net.UDPAddr, a *net.UDPAddr) bool {
	for _, x := range list {
		if x.IP.Equal(a.IP) && x.Port == a.Port {
			return true
		}
	}
	return false
}

// maskAddr hides the first octets of an IPv4 address: *.*.*.123:port.
func maskAddr(a *net.UDPAddr) string {
	if a == nil {
		return "?"
	}
	ip := a.IP.To4()
	if ip == nil {
		return "[ipv6]"
	}
	if ip.IsPrivate() || ip.IsLoopback() {
		return a.String()
	}
	return fmt.Sprintf("*.*.*.%d:%d", ip[3], a.Port)
}
