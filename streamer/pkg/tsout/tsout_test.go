package tsout

import (
	"bytes"
	"testing"

	"github.com/AlexxIT/go2rtc/pkg/core"
	"github.com/AlexxIT/go2rtc/pkg/mpegts"

	"github.com/leoledmag/ha-xiaomi-cloud-camera/streamer/pkg/miss"
)

// Minimal H.265 access units in Annex B: VPS, SPS, PPS + IDR, then a P frame. The parameter
// sets are syntactically valid enough for go2rtc to build a codec from them.
var (
	vps = []byte{0x40, 0x01, 0x0c, 0x01, 0xff, 0xff, 0x01, 0x60, 0x00, 0x00, 0x03, 0x00, 0x90, 0x00, 0x00, 0x03, 0x00, 0x00, 0x03, 0x00, 0x5d, 0x95, 0x98, 0x09}
	sps = []byte{0x42, 0x01, 0x01, 0x01, 0x60, 0x00, 0x00, 0x03, 0x00, 0x90, 0x00, 0x00, 0x03, 0x00, 0x00, 0x03, 0x00, 0x5d, 0xa0, 0x02, 0x80, 0x80, 0x2d, 0x16, 0x59, 0x59, 0xa4, 0x93, 0x2b, 0xc0, 0x5a, 0x80, 0x80, 0x80, 0x82}
	pps = []byte{0x44, 0x01, 0xc1, 0x72, 0xb4, 0x62, 0x40}
	idr = []byte{0x26, 0x01, 0xaf, 0x06, 0xb8, 0x11, 0x22, 0x33}
	pfr = []byte{0x02, 0x01, 0xd0, 0x09, 0x44, 0x55}
)

func annexB(nalus ...[]byte) []byte {
	var b []byte
	for _, n := range nalus {
		b = append(b, 0, 0, 0, 1)
		b = append(b, n...)
	}
	return b
}

func TestWriterH265WithAudio(t *testing.T) {
	var buf bytes.Buffer
	w := New(&buf)

	// P frame and audio before the first keyframe: no output yet, audio decides the track.
	must(t, w.Write(&miss.Packet{CodecID: miss.CodecH265, Timestamp: 0, Payload: annexB(pfr)}))
	must(t, w.Write(&miss.Packet{CodecID: miss.CodecPCMA, Timestamp: 10, Payload: make([]byte, 160)}))
	if buf.Len() != 0 || w.Started() {
		t.Fatal("output before keyframe")
	}
	for i := 0; i < 30; i++ {
		ts := uint64(100 + i*66)
		payload := annexB(pfr)
		if i%10 == 0 {
			payload = annexB(vps, sps, pps, idr)
		}
		must(t, w.Write(&miss.Packet{CodecID: miss.CodecH265, Timestamp: ts, Payload: payload}))
		must(t, w.Write(&miss.Packet{CodecID: miss.CodecPCMA, Timestamp: ts, Payload: make([]byte, 160)}))
	}
	if buf.Len() == 0 || buf.Len()%188 != 0 || buf.Bytes()[0] != mpegts.SyncByte {
		t.Fatalf("not a TS stream: %d bytes", buf.Len())
	}

	// go2rtc must recognise both tracks.
	prod, err := mpegts.Open(bytes.NewReader(buf.Bytes()))
	if err != nil {
		t.Fatal(err)
	}
	var names []string
	for _, m := range prod.GetMedias() {
		for _, c := range m.Codecs {
			names = append(names, c.Name)
		}
	}
	if len(names) != 2 || names[0] != core.CodecH265 || names[1] != core.CodecPCMA {
		t.Fatalf("tracks %v", names)
	}
}

func TestWriterIgnoresUnknownCodec(t *testing.T) {
	var buf bytes.Buffer
	w := New(&buf)
	must(t, w.Write(&miss.Packet{CodecID: 9999, Payload: []byte{1, 2, 3}}))
	if buf.Len() != 0 {
		t.Fatal("unexpected output")
	}
}

func must(t *testing.T, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}
