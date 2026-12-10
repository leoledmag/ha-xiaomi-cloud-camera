// Package tsout writes MISS media packets as an MPEG-TS stream (H.264/H.265 video and
// G.711 audio), the format go2rtc's exec source detects on its own.
package tsout

import (
	"io"
	"slices"

	"github.com/AlexxIT/go2rtc/pkg/h264"
	"github.com/AlexxIT/go2rtc/pkg/h264/annexb"
	"github.com/AlexxIT/go2rtc/pkg/h265"
	"github.com/AlexxIT/go2rtc/pkg/mpegts"

	"github.com/leoledmag/ha-xiaomi-cloud-camera/streamer/pkg/miss"
)

// MISS timestamps are milliseconds.
const clockRate = 1000

// Writer muxes packets to w. Output starts at the first video keyframe that carries the
// parameter sets, so the reader can identify the codec from the first packet; audio seen
// before that point decides whether the stream has an audio track.
type Writer struct {
	w     io.Writer
	muxer *mpegts.Muxer

	audioType byte // mpegts stream type of the audio seen so far (0 = none)
	started   bool
	videoPID  uint16
	audioPID  uint16
	hasAudio  bool
	videoID   uint32
}

// New returns a Writer on w.
func New(w io.Writer) *Writer { return &Writer{w: w} }

// Started reports whether the stream header has been written.
func (t *Writer) Started() bool { return t.started }

// Write adds one packet. Unsupported codecs are ignored.
func (t *Writer) Write(p *miss.Packet) error {
	switch p.CodecID {
	case miss.CodecH264, miss.CodecH265:
		return t.writeVideo(p)
	case miss.CodecPCMA, miss.CodecPCMU:
		return t.writeAudio(p)
	}
	return nil
}

func (t *Writer) writeVideo(p *miss.Packet) error {
	avcc := annexb.EncodeToAVCC(p.Payload)
	if len(avcc) == 0 {
		return nil
	}
	key := isKeyframe(p.CodecID, avcc)

	if !t.started {
		if !key || !hasParameterSets(p.CodecID, avcc) {
			return nil
		}
		t.start(p.CodecID)
	} else if p.CodecID != t.videoID {
		return nil // codec change mid-stream: ignore rather than corrupt the output
	}

	var out []byte
	if key {
		out = t.muxer.GetHeader() // repeat PAT/PMT at every keyframe
	}
	out = append(out, t.muxer.GetPayload(t.videoPID, uint32(p.Timestamp), avcc)...)
	_, err := t.w.Write(out)
	return err
}

func (t *Writer) writeAudio(p *miss.Packet) error {
	st := byte(mpegts.StreamTypePCMATapo)
	if p.CodecID == miss.CodecPCMU {
		st = mpegts.StreamTypePCMUTapo
	}
	if !t.started {
		t.audioType = st
		return nil
	}
	if !t.hasAudio || st != t.audioType || len(p.Payload) == 0 {
		return nil
	}
	_, err := t.w.Write(t.muxer.GetPayload(t.audioPID, uint32(p.Timestamp), p.Payload))
	return err
}

func (t *Writer) start(codec uint32) {
	t.muxer = mpegts.NewMuxer()
	t.videoID = codec
	st := byte(mpegts.StreamTypeH265)
	if codec == miss.CodecH264 {
		st = mpegts.StreamTypeH264
	}
	t.videoPID = t.muxer.AddTrack(st, clockRate)
	if t.audioType != 0 {
		t.audioPID = t.muxer.AddTrack(t.audioType, clockRate)
		t.hasAudio = true
	}
	t.started = true
}

func isKeyframe(codec uint32, avcc []byte) bool {
	if codec == miss.CodecH264 {
		return h264.IsKeyframe(avcc)
	}
	return h265.IsKeyframe(avcc)
}

func hasParameterSets(codec uint32, avcc []byte) bool {
	if codec == miss.CodecH264 {
		var types []byte
		for b := avcc; len(b) > 4; {
			size := annexb.AVCCNALUSize(b)
			if size == 0 || size > len(b) {
				break
			}
			types = append(types, b[4]&0x1F)
			b = b[size:]
		}
		return slices.Contains(types, h264.NALUTypeSPS) && slices.Contains(types, h264.NALUTypePPS)
	}
	types := h265.Types(avcc)
	return slices.Contains(types, h265.NALUTypeVPS) && slices.Contains(types, h265.NALUTypeSPS) &&
		slices.Contains(types, h265.NALUTypePPS)
}
