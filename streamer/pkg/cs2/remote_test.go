package cs2

import (
	"context"
	"encoding/binary"
	"net"
	"testing"
	"time"
)

// fakeNet simulates a CS2 server and a camera on loopback. It follows the flow as we understand
// it from the library (docs/cs2-protocol.md); it checks that DialRemote is consistent with that
// understanding, not that real servers behave this way.
type fakeNet struct {
	t      *testing.T
	cipher *Cipher
	server *net.UDPConn
	device *net.UDPConn
	did    DID
}

func newFakeNet(t *testing.T, key string) *fakeNet {
	listen := func() *net.UDPConn {
		c, err := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1)})
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = c.Close() })
		return c
	}
	did, _ := ParseDID("TEST-000042-ABCDE")
	return &fakeNet{t: t, cipher: NewCipher(key), server: listen(), device: listen(), did: did}
}

func (f *fakeNet) read(c *net.UDPConn) (byte, []byte, *net.UDPAddr, bool) {
	buf := make([]byte, 2048)
	n, from, err := c.ReadFromUDP(buf)
	if err != nil {
		return 0, nil, nil, false
	}
	typ, payload, err := ParsePacket(f.cipher.Decrypt(buf[:n]))
	if err != nil {
		return 0xFF, nil, from, true // a copy in the other encryption mode
	}
	return typ, payload, from, true
}

func (f *fakeNet) write(c *net.UDPConn, to *net.UDPAddr, pkt []byte) {
	_, _ = c.WriteToUDP(f.cipher.Encrypt(pkt), to)
}

func (f *fakeNet) runServer(clientCh chan<- *net.UDPAddr) {
	deviceAddr := f.device.LocalAddr().(*net.UDPAddr)
	for {
		typ, payload, from, ok := f.read(f.server)
		if !ok {
			return
		}
		switch typ {
		case MsgHello:
			f.write(f.server, from, Packet(MsgHelloAck, MarshalAddr(from)))
		case MsgP2PReq:
			if len(payload) != 36 || string(payload[:20]) != string(f.did.Bytes()) {
				f.t.Errorf("bad P2P_REQ payload %x", payload)
				continue
			}
			f.write(f.server, from, Packet(MsgP2PReqAck, []byte{0, 0, 0, 0}))
			f.write(f.server, from, Packet(MsgPunchTo, MarshalAddr(deviceAddr)))
			select {
			case clientCh <- from:
			default:
			}
		}
	}
}

func (f *fakeNet) runDevice(clientCh <-chan *net.UDPAddr) {
	client := <-clientCh
	f.write(f.device, client, PunchPkt(f.did))
	for {
		typ, _, from, ok := f.read(f.device)
		if !ok {
			return
		}
		switch typ {
		case MsgPunchPkt:
			f.write(f.device, from, P2PRdy(f.did))
		case MsgP2PRdy:
			// Connected: send one command on channel 0 (DRW seq 0).
			cmd := binary.LittleEndian.AppendUint32(nil, 0x101)
			cmd = append(cmd, `{"result":"success"}`...)
			drw := []byte{0xD1, 0, 0, 0}
			drw = binary.BigEndian.AppendUint32(drw, uint32(len(cmd)))
			f.write(f.device, from, Packet(MsgDRW, append(drw, cmd...)))
		case MsgDRWAck:
			return
		}
	}
}

func TestDialRemoteFakeNetwork(t *testing.T) {
	for _, key := range []string{"", "SECRETKEY"} {
		t.Run("key="+key, func(t *testing.T) {
			f := newFakeNet(t, key)
			clientCh := make(chan *net.UDPAddr, 1)
			go f.runServer(clientCh)
			go f.runDevice(clientCh)

			srv := f.server.LocalAddr().(*net.UDPAddr)
			conn, err := DialRemote(context.Background(), RemoteOptions{
				DID:     f.did,
				Init:    &InitString{Servers: []net.IP{srv.IP}, Key: key},
				Timeout: 5 * time.Second,
				Port:    srv.Port,
			})
			if err != nil {
				t.Fatal(err)
			}
			defer conn.Close()

			cmd, data, err := conn.ReadCommand()
			if err != nil || cmd != 0x101 || string(data) != `{"result":"success"}` {
				t.Fatalf("cmd %x data %q err %v", cmd, data, err)
			}
		})
	}
}

func TestDialRemoteNoServer(t *testing.T) {
	// A port nobody listens on: the error must say the servers did not answer.
	c, _ := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1)})
	port := c.LocalAddr().(*net.UDPAddr).Port
	_ = c.Close()
	did, _ := ParseDID("TEST-000042-ABCDE")
	_, err := DialRemote(context.Background(), RemoteOptions{
		DID:     did,
		Init:    &InitString{Servers: []net.IP{net.IPv4(127, 0, 0, 1)}},
		Timeout: 1500 * time.Millisecond,
		Port:    port,
	})
	if err == nil {
		t.Fatal("expected an error")
	}
	t.Log(err)
}

// fakeRelayNet: punching never works (the camera address is dead); the server answers LST_REQ
// with RLY_TO, and the relay answers RLY_PKT with RLY_RDY and then forwards camera data.
func TestDialRemoteRelay(t *testing.T) {
	f := newFakeNet(t, "")
	relay := f.device // the "device" socket plays the relay
	relayAddr := relay.LocalAddr().(*net.UDPAddr)
	dead := &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1), Port: 9} // discard
	const mark = 0x01020304

	go func() {
		for {
			typ, _, from, ok := f.read(f.server)
			if !ok {
				return
			}
			switch typ {
			case MsgHello:
				f.write(f.server, from, Packet(MsgHelloAck, MarshalAddr(from)))
			case MsgP2PReq:
				f.write(f.server, from, Packet(MsgP2PReqAck, []byte{0, 0, 0, 0}))
				f.write(f.server, from, Packet(MsgPunchTo, MarshalAddr(dead)))
			case MsgListReq1:
				rt := append(MarshalAddr(relayAddr), 0, 0, 0, 0)
				binary.BigEndian.PutUint32(rt[16:], mark)
				f.write(f.server, from, Packet(MsgRlyTo, rt))
			}
		}
	}()
	go func() {
		ready := false
		for {
			typ, payload, from, ok := f.read(relay)
			if !ok {
				return
			}
			if typ == MsgRlyPkt && !ready {
				if binary.BigEndian.Uint32(payload) != mark || string(payload[4:24]) != string(f.did.Bytes()) || payload[24] != 0 {
					t.Errorf("bad RLY_PKT %x", payload)
					continue
				}
				ready = true
				f.write(relay, from, Packet(MsgRlyRdy, f.did.Bytes()))
				cmd := binary.LittleEndian.AppendUint32(nil, 0x101)
				cmd = append(cmd, `{"result":"success"}`...)
				drw := binary.BigEndian.AppendUint32([]byte{0xD1, 0, 0, 0}, uint32(len(cmd)))
				f.write(relay, from, Packet(MsgDRW, append(drw, cmd...)))
			}
		}
	}()

	srv := f.server.LocalAddr().(*net.UDPAddr)
	conn, err := DialRemote(context.Background(), RemoteOptions{
		DID:     f.did,
		Init:    &InitString{Servers: []net.IP{srv.IP}},
		Timeout: 10 * time.Second,
		Port:    srv.Port,
	})
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	cmd, data, err := conn.ReadCommand()
	if err != nil || cmd != 0x101 || string(data) != `{"result":"success"}` {
		t.Fatalf("cmd %x data %q err %v", cmd, data, err)
	}
}

// The client-initiated relay: LST_REQ -> list; RLY_HELLO/ACK; RLY_PORT/ACK (mark, port);
// RLY_REQ to the server; the relay data port then sends RLY_RDY and the camera data.
func TestDialRemoteRelayRegistration(t *testing.T) {
	f := newFakeNet(t, "")
	relay := f.device
	relayAddr := relay.LocalAddr().(*net.UDPAddr)
	data, err := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1)})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = data.Close() })
	dataAddr := data.LocalAddr().(*net.UDPAddr)
	dead := &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1), Port: 9}
	const mark = 0x0a0b0c0d

	go func() {
		for {
			typ, payload, from, ok := f.read(f.server)
			if !ok {
				return
			}
			switch typ {
			case MsgHello:
				f.write(f.server, from, Packet(MsgHelloAck, MarshalAddr(from)))
			case MsgP2PReq:
				f.write(f.server, from, Packet(MsgP2PReqAck, []byte{0, 0, 0, 0}))
				f.write(f.server, from, Packet(MsgPunchTo, MarshalAddr(dead)))
			case MsgListReq1:
				lst := []byte{1, 0, 0, 0}
				f.write(f.server, from, Packet(MsgListReqAck, append(lst, MarshalAddr(relayAddr)...)))
			case MsgRlyReq:
				want := RlyReq(f.did, dataAddr, mark)[4:]
				if string(payload) != string(want) {
					t.Errorf("RLY_REQ %x, want %x", payload, want)
					continue
				}
				// The camera joined the relay: the relay data port talks to the client.
				f.write(data, from, Packet(MsgRlyRdy, f.did.Bytes()))
				cmd := binary.LittleEndian.AppendUint32(nil, 0x101)
				cmd = append(cmd, `{"result":"success"}`...)
				drw := binary.BigEndian.AppendUint32([]byte{0xD1, 0, 0, 0}, uint32(len(cmd)))
				f.write(data, from, Packet(MsgDRW, append(drw, cmd...)))
			}
		}
	}()
	go func() {
		for {
			typ, _, from, ok := f.read(relay)
			if !ok {
				return
			}
			switch typ {
			case MsgRlyHello:
				f.write(relay, from, Packet(MsgRlyHelloAck, nil))
			case MsgRlyPort:
				ack := binary.BigEndian.AppendUint32(nil, mark)
				ack = binary.BigEndian.AppendUint16(ack, uint16(dataAddr.Port))
				f.write(relay, from, Packet(MsgRlyPortAck, append(ack, 0, 0)))
			}
		}
	}()

	srv := f.server.LocalAddr().(*net.UDPAddr)
	conn, err := DialRemote(context.Background(), RemoteOptions{
		DID:     f.did,
		Init:    &InitString{Servers: []net.IP{srv.IP}},
		Timeout: 10 * time.Second,
		Port:    srv.Port,
	})
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	cmd, got, err := conn.ReadCommand()
	if err != nil || cmd != 0x101 || string(got) != `{"result":"success"}` {
		t.Fatalf("cmd %x data %q err %v", cmd, got, err)
	}
}
