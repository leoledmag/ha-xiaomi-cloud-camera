// Package xmcam opens a MISS media session with a Xiaomi camera through the cloud: vendor
// parameters, CS2 connection (direct or through the relay) and MISS login.
package xmcam

import (
	"context"
	"fmt"
	"time"

	"github.com/leoledmag/ha-xiaomi-cloud-camera/streamer/pkg/cs2"
	"github.com/leoledmag/ha-xiaomi-cloud-camera/streamer/pkg/micloud"
	"github.com/leoledmag/ha-xiaomi-cloud-camera/streamer/pkg/miss"
)

// Options for Open.
type Options struct {
	Region  string
	DID     string // Xiaomi device id
	Quality string // hd, sd or auto
	Audio   bool
	LANHost string        // optional: connect on the LAN (go2rtc method) instead of remotely
	Timeout time.Duration // CS2 handshake timeout; default 25 s
	Logf    func(format string, args ...any)
}

// Session is a started media session.
type Session struct {
	*miss.Client
	Conn   *cs2.Conn
	Vendor *micloud.VendorInfo
}

// Close stops the media and closes the connection.
func (s *Session) Close() error {
	_ = s.StopMedia()
	return s.Client.Close()
}

// Open connects to the camera and starts the media.
func Open(ctx context.Context, cloud micloud.Requester, o Options) (*Session, error) {
	logf := o.Logf
	if logf == nil {
		logf = func(string, ...any) {}
	}
	if o.Timeout == 0 {
		o.Timeout = 25 * time.Second
	}

	v, err := micloud.GetVendor(cloud, o.Region, o.DID)
	if err != nil {
		return nil, err
	}
	logf("vendor %s, p2p_id %s", micloud.VendorName(v.Vendor), micloud.Mask(v.P2PID))
	if v.Vendor != micloud.VendorCS2 {
		return nil, fmt.Errorf("the cloud chose vendor %s; only CS2 is implemented", micloud.VendorName(v.Vendor))
	}

	var conn *cs2.Conn
	if o.LANHost != "" {
		conn, err = cs2.DialLAN(o.LANHost, "")
	} else {
		var init *cs2.InitString
		var did cs2.DID
		if init, err = cs2.ParseInitString(v.InitString); err != nil {
			return nil, err
		}
		if did, err = cs2.ParseDID(v.P2PID); err != nil {
			return nil, err
		}
		conn, err = cs2.DialRemote(ctx, cs2.RemoteOptions{DID: did, Init: init, Timeout: o.Timeout})
	}
	if err != nil {
		return nil, err
	}

	client, err := miss.Login(conn, miss.Keys{
		ClientPublic: v.ClientPublic, ClientPrivate: v.ClientPrivate,
		DevicePublic: v.DevicePublic, Sign: v.Sign,
	})
	if err != nil {
		_ = conn.Close()
		return nil, err
	}
	if err = client.StartMedia(o.Quality, o.Audio); err != nil {
		_ = client.Close()
		return nil, err
	}
	return &Session{Client: client, Conn: conn, Vendor: v}, nil
}
