// Package micloud asks the Xiaomi cloud for the P2P parameters of a camera.
package micloud

import (
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"strings"

	"github.com/AlexxIT/go2rtc/pkg/xiaomi"
	"github.com/AlexxIT/go2rtc/pkg/xiaomi/crypto"
)

// Vendor ids returned by miss_get_vendor.
const (
	VendorTUTK  = 1
	VendorAgora = 3
	VendorCS2   = 4
	VendorMTP   = 6
)

// VendorName returns a readable vendor name.
func VendorName(id int) string {
	switch id {
	case VendorTUTK:
		return "TUTK"
	case VendorAgora:
		return "Agora"
	case VendorCS2:
		return "CS2"
	case VendorMTP:
		return "MTP"
	}
	return fmt.Sprintf("unknown(%d)", id)
}

// BaseURL returns the API URL of a region (cn has no prefix).
func BaseURL(region string) string {
	if region == "" || region == "cn" {
		return "https://api.io.mi.com/app"
	}
	return "https://" + region + ".api.io.mi.com/app"
}

// Requester is satisfied by *xiaomi.Cloud.
type Requester interface {
	Request(baseURL, apiURL, params string, headers map[string]string) ([]byte, error)
}

var _ Requester = (*xiaomi.Cloud)(nil)

// VendorInfo is the answer of /v2/device/miss_get_vendor plus the local key pair.
type VendorInfo struct {
	Vendor        int
	P2PID         string // CS2 DID or TUTK UID
	InitString    string
	ClientPublic  string
	ClientPrivate string
	DevicePublic  string
	Sign          string
}

type vendorResponse struct {
	Vendor struct {
		ID     int `json:"vendor"`
		Params struct {
			P2PID      string `json:"p2p_id"`
			InitString string `json:"init_string"`
		} `json:"vendor_params"`
	} `json:"vendor"`
	PublicKey string `json:"public_key"`
	Sign      string `json:"sign"`
}

// GetVendor generates a key pair and asks the cloud how to reach the camera did.
func GetVendor(c Requester, region, did string) (*VendorInfo, error) {
	pub, priv, err := crypto.GenerateKey()
	if err != nil {
		return nil, err
	}
	params := fmt.Sprintf(`{"app_pubkey":"%x","did":"%s","support_vendors":"TUTK_CS2_MTP"}`, pub, did)
	raw, err := c.Request(BaseURL(region), "/v2/device/miss_get_vendor", params, nil)
	if err != nil {
		return nil, fmt.Errorf("miss_get_vendor: %w", err)
	}
	return parseVendor(raw, pub, priv)
}

func parseVendor(raw []byte, pub, priv []byte) (*VendorInfo, error) {
	var v vendorResponse
	if err := json.Unmarshal(raw, &v); err != nil {
		return nil, fmt.Errorf("miss_get_vendor: %w", err)
	}
	if v.PublicKey == "" || v.Sign == "" {
		return nil, errors.New("miss_get_vendor: answer without public_key/sign")
	}
	return &VendorInfo{
		Vendor:        v.Vendor.ID,
		P2PID:         v.Vendor.Params.P2PID,
		InitString:    v.Vendor.Params.InitString,
		ClientPublic:  hex.EncodeToString(pub),
		ClientPrivate: hex.EncodeToString(priv),
		DevicePublic:  v.PublicKey,
		Sign:          v.Sign,
	}, nil
}

// Mask keeps the first and last characters of a secret for logs.
func Mask(s string) string {
	if len(s) <= 8 {
		return strings.Repeat("*", len(s))
	}
	return s[:3] + strings.Repeat("*", 6) + s[len(s)-3:]
}

// Device is one entry of /home/device_list or /v2/home/home_device_list.
type Device struct {
	DID      string `json:"did"`
	Name     string `json:"name"`
	Model    string `json:"model"`
	IsOnline bool   `json:"isOnline"`
	Shared   bool   `json:"-"`
}

// IsCamera reports whether the model looks like a camera.
func (d Device) IsCamera() bool {
	return strings.Contains(d.Model, ".camera.") || strings.Contains(d.Model, ".cateye.")
}

// GetCameras lists the account's cameras, including those in homes that other accounts share
// with it. ownUserID is the account id (shared homes are those owned by someone else).
// warn receives non-fatal errors of the shared part; it may be nil.
func GetCameras(c Requester, region, ownUserID string, warn func(error)) ([]Device, error) {
	base := BaseURL(region)
	raw, err := c.Request(base, "/home/device_list", `{"getVirtualModel":false,"getHuamiDevices":0}`, nil)
	if err != nil {
		return nil, fmt.Errorf("device_list: %w", err)
	}
	var own struct {
		List []Device `json:"list"`
	}
	if err = json.Unmarshal(raw, &own); err != nil {
		return nil, fmt.Errorf("device_list: %w", err)
	}

	seen := map[string]bool{}
	var cams []Device
	add := func(d Device) {
		if d.IsCamera() && !seen[d.DID] {
			seen[d.DID] = true
			cams = append(cams, d)
		}
	}
	for _, d := range own.List {
		add(d)
	}

	shared, err := sharedDevices(c, base, ownUserID)
	if err != nil && warn != nil {
		warn(fmt.Errorf("shared devices: %w", err))
	}
	for _, d := range shared {
		d.Shared = true
		add(d)
	}
	return cams, nil
}

type home struct{ id, owner int64 }

func sharedDevices(c Requester, base, ownUserID string) ([]Device, error) {
	homes := map[home]bool{}

	raw, err := c.Request(base, "/v2/homeroom/gethome",
		`{"fg":true,"fetch_share":true,"fetch_share_dev":true,"limit":300,"app_ver":7}`, nil)
	if err != nil {
		return nil, fmt.Errorf("gethome: %w", err)
	}
	var gh struct {
		HomeList []struct {
			ID  json.Number `json:"id"`
			UID json.Number `json:"uid"`
		} `json:"homelist"`
	}
	if err = json.Unmarshal(raw, &gh); err != nil {
		return nil, fmt.Errorf("gethome: %w", err)
	}
	for _, h := range gh.HomeList {
		id, _ := h.ID.Int64()
		uid, _ := h.UID.Int64()
		if id != 0 && uid != 0 && h.UID.String() != ownUserID {
			homes[home{id, uid}] = true
		}
	}

	if raw, err = c.Request(base, "/v2/user/get_device_cnt", `{"fetch_own":true,"fetch_share":true}`, nil); err == nil {
		var cnt struct {
			Share struct {
				Family []struct {
					HomeID    json.Number `json:"home_id"`
					HomeOwner json.Number `json:"home_owner"`
				} `json:"share_family"`
			} `json:"share"`
		}
		if json.Unmarshal(raw, &cnt) == nil {
			for _, h := range cnt.Share.Family {
				id, _ := h.HomeID.Int64()
				uid, _ := h.HomeOwner.Int64()
				if id != 0 && uid != 0 {
					homes[home{id, uid}] = true
				}
			}
		}
	}

	var out []Device
	for h := range homes {
		start := ""
		for page := 0; page < 20; page++ {
			params := fmt.Sprintf(`{"home_owner":%d,"home_id":%d,"limit":300,"start_did":%q,"get_split_device":false,"support_smart_home":true}`, h.owner, h.id, start)
			raw, err = c.Request(base, "/v2/home/home_device_list", params, nil)
			if err != nil {
				return out, fmt.Errorf("home_device_list: %w", err)
			}
			var res struct {
				Devices []Device `json:"device_info"`
				HasMore bool     `json:"has_more"`
				MaxDID  string   `json:"max_did"`
			}
			if err = json.Unmarshal(raw, &res); err != nil {
				return out, fmt.Errorf("home_device_list: %w", err)
			}
			out = append(out, res.Devices...)
			if !res.HasMore || res.MaxDID == "" {
				break
			}
			start = res.MaxDID
		}
	}
	return out, nil
}
