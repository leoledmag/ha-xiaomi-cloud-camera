package micloud

import (
	"errors"
	"strings"
	"testing"
)

type fakeCloud struct {
	base, api, params string
	answer            string
	err               error
}

func (f *fakeCloud) Request(baseURL, apiURL, params string, _ map[string]string) ([]byte, error) {
	f.base, f.api, f.params = baseURL, apiURL, params
	return []byte(f.answer), f.err
}

func TestGetVendor(t *testing.T) {
	f := &fakeCloud{answer: `{"vendor":{"vendor":4,"vendor_params":{"p2p_id":"ABC-000001-XYZ","init_string":"DRFT:KEY","expires":1}},"public_key":"aa","sign":"bb"}`}
	v, err := GetVendor(f, "de", "123456")
	if err != nil {
		t.Fatal(err)
	}
	if f.base != "https://de.api.io.mi.com/app" || f.api != "/v2/device/miss_get_vendor" {
		t.Fatal(f.base, f.api)
	}
	if !strings.Contains(f.params, `"did":"123456"`) || !strings.Contains(f.params, `"app_pubkey":"`+v.ClientPublic+`"`) {
		t.Fatal(f.params)
	}
	if v.Vendor != VendorCS2 || v.P2PID != "ABC-000001-XYZ" || v.InitString != "DRFT:KEY" || v.DevicePublic != "aa" || v.Sign != "bb" {
		t.Fatalf("%+v", v)
	}
	if len(v.ClientPrivate) != 64 {
		t.Fatal("private key")
	}
}

func TestGetVendorErrors(t *testing.T) {
	if _, err := GetVendor(&fakeCloud{err: errors.New("xiaomi: no available vendor support")}, "cn", "1"); err == nil {
		t.Fatal("expected error")
	}
	if _, err := GetVendor(&fakeCloud{answer: `{"vendor":{"vendor":4}}`}, "cn", "1"); err == nil {
		t.Fatal("expected error without keys")
	}
}

func TestBaseURLAndMask(t *testing.T) {
	if BaseURL("cn") != "https://api.io.mi.com/app" || BaseURL("sg") != "https://sg.api.io.mi.com/app" {
		t.Fatal("base url")
	}
	if Mask("abcdefghijkl") != "abc******jkl" || Mask("short") != "*****" {
		t.Fatal(Mask("abcdefghijkl"))
	}
	if VendorName(4) != "CS2" || VendorName(9) != "unknown(9)" {
		t.Fatal("vendor name")
	}
}

func TestGetCameras(t *testing.T) {
	f := &fakeCloud{answer: `{"list":[{"did":"1","name":"Tienda","model":"isa.camera.hlc7","isOnline":true},{"did":"2","name":"Luz","model":"yeelink.light.x"}]}`}
	cams, err := GetCameras(f, "de")
	if err != nil || len(cams) != 1 || cams[0].DID != "1" || !cams[0].IsOnline || f.api != "/home/device_list" {
		t.Fatalf("%+v %v", cams, err)
	}
}
