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

type routeCloud map[string]func(params string) (string, error)

func (r routeCloud) Request(_, apiURL, params string, _ map[string]string) ([]byte, error) {
	h, ok := r[apiURL]
	if !ok {
		return nil, errors.New("unexpected " + apiURL)
	}
	s, err := h(params)
	return []byte(s), err
}

func TestGetCameras(t *testing.T) {
	var pages []string
	c := routeCloud{
		"/home/device_list": func(string) (string, error) {
			return `{"list":[{"did":"1","name":"Mia","model":"isa.camera.hlc7","isOnline":true},{"did":"2","model":"yeelink.light.x"}]}`, nil
		},
		"/v2/homeroom/gethome": func(string) (string, error) {
			return `{"homelist":[{"id":10,"uid":42},{"id":20,"uid":999}]}`, nil
		},
		"/v2/user/get_device_cnt": func(string) (string, error) {
			return `{"share":{"share_family":[{"home_id":20,"home_owner":999},{"home_id":30,"home_owner":888}]}}`, nil
		},
		"/v2/home/home_device_list": func(p string) (string, error) {
			pages = append(pages, p)
			switch {
			case strings.Contains(p, `"home_id":20`) && strings.Contains(p, `"start_did":""`):
				return `{"device_info":[{"did":"1","model":"isa.camera.hlc7"},{"did":"3","name":"Tienda","model":"isa.camera.hlc7"}],"has_more":true,"max_did":"3"}`, nil
			case strings.Contains(p, `"home_id":20`):
				return `{"device_info":[{"did":"4","model":"chuangmi.camera.x"}],"has_more":false}`, nil
			}
			return `{"device_info":[{"did":"5","model":"yeelink.light.x"}]}`, nil
		},
	}
	cams, err := GetCameras(c, "de", "42", nil)
	if err != nil {
		t.Fatal(err)
	}
	got := map[string]bool{}
	for _, d := range cams {
		got[d.DID] = d.Shared
	}
	if len(got) != 3 || got["1"] || !got["3"] || !got["4"] {
		t.Fatalf("%+v", cams)
	}
	if len(pages) != 3 {
		t.Fatalf("pages %v", pages)
	}
}

func TestGetCamerasSharedFailureKeepsOwn(t *testing.T) {
	c := routeCloud{
		"/home/device_list": func(string) (string, error) {
			return `{"list":[{"did":"1","model":"isa.camera.hlc7"}]}`, nil
		},
	}
	var warned error
	cams, err := GetCameras(c, "de", "42", func(e error) { warned = e })
	if err != nil || len(cams) != 1 || warned == nil {
		t.Fatalf("%+v %v %v", cams, err, warned)
	}
}
