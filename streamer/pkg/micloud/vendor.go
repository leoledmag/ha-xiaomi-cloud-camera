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

// Device is one entry of /home/device_list.
type Device struct {
	DID      string `json:"did"`
	Name     string `json:"name"`
	Model    string `json:"model"`
	IsOnline bool   `json:"isOnline"`
}

// GetCameras lists the account's devices whose model contains ".camera." or ".cateye.".
func GetCameras(c Requester, region string) ([]Device, error) {
	raw, err := c.Request(BaseURL(region), "/home/device_list", `{"getVirtualModel":false,"getHuamiDevices":0}`, nil)
	if err != nil {
		return nil, fmt.Errorf("device_list: %w", err)
	}
	var v struct {
		List []Device `json:"list"`
	}
	if err = json.Unmarshal(raw, &v); err != nil {
		return nil, fmt.Errorf("device_list: %w", err)
	}
	var cams []Device
	for _, d := range v.List {
		if strings.Contains(d.Model, ".camera.") || strings.Contains(d.Model, ".cateye.") {
			cams = append(cams, d)
		}
	}
	return cams, nil
}
