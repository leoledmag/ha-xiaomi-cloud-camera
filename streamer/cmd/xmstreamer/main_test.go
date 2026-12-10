package main

import (
	"strings"
	"testing"

	"github.com/leoledmag/ha-xiaomi-cloud-camera/streamer/pkg/micloud"
)

func TestBuildConfig(t *testing.T) {
	cams := []camera{{entry: "E1", dev: micloud.Device{DID: "1022", Name: "Tienda", Model: "isa.camera.hlc7"}}}
	y := buildConfig(cams, "/usr/local/bin/xmstreamer", "127.0.0.1:8655", "127.0.0.1:11984", "info", false)
	for _, want := range []string{
		`  listen: "127.0.0.1:8655"`,
		`  "1022_raw": "exec:/usr/local/bin/xmstreamer stream -entry E1 -did 1022 -quality sd#killsignal=15#killtimeout=5"`,
		`  "1022": "ffmpeg:1022_raw#video=h264#audio=aac"`,
		`  "1022_hd_raw": "exec:/usr/local/bin/xmstreamer stream -entry E1 -did 1022 -quality hd#killsignal=15#killtimeout=5"`,
		`  "1022_hd": "ffmpeg:1022_hd_raw#video=h264#audio=aac"`,
	} {
		if !strings.Contains(y, want) {
			t.Fatalf("missing %q in\n%s", want, y)
		}
	}
	if !strings.Contains(buildConfig(nil, "x", "a", "b", "info", true), "streams:\n  {}") {
		t.Fatal("empty streams")
	}
	if !strings.Contains(buildConfig(cams, "x", "a", "b", "info", true), "#audio=aac#hardware") {
		t.Fatal("hardware flag")
	}
}
