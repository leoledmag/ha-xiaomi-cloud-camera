// Package hacreds reads the Xiaomi sessions that the Home Assistant integration
// xiaomi_cloud_camera keeps in .storage/core.config_entries, so the add-on needs no
// credentials of its own.
package hacreds

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
)

// Domain of the integration.
const Domain = "xiaomi_cloud_camera"

// DefaultPaths are where the file is mapped inside an add-on (new and old mapping).
var DefaultPaths = []string{
	"/homeassistant/.storage/core.config_entries",
	"/config/.storage/core.config_entries",
}

// Account is one configured Xiaomi account.
type Account struct {
	EntryID   string
	Title     string
	Region    string
	UserID    string
	PassToken string
}

type file struct {
	Data struct {
		Entries []struct {
			EntryID    string `json:"entry_id"`
			Domain     string `json:"domain"`
			Title      string `json:"title"`
			DisabledBy any    `json:"disabled_by"`
			Data       struct {
				Region      string `json:"region"`
				Credentials struct {
					UserID    json.RawMessage `json:"user_id"`
					PassToken string          `json:"pass_token"`
				} `json:"credentials"`
			} `json:"data"`
		} `json:"entries"`
	} `json:"data"`
}

// Load reads the accounts from path, or from the first DefaultPaths that exists if path is "".
func Load(path string) ([]Account, error) {
	var b []byte
	var err error
	if path != "" {
		b, err = os.ReadFile(path)
	} else {
		err = errors.New("Home Assistant storage not found (is homeassistant_config mapped?)")
		for _, p := range DefaultPaths {
			if b, err = os.ReadFile(p); err == nil {
				break
			}
		}
	}
	if err != nil {
		return nil, err
	}
	return Parse(b)
}

// Parse decodes core.config_entries.
func Parse(b []byte) ([]Account, error) {
	var f file
	if err := json.Unmarshal(b, &f); err != nil {
		return nil, fmt.Errorf("core.config_entries: %w", err)
	}
	var out []Account
	for _, e := range f.Data.Entries {
		if e.Domain != Domain || e.DisabledBy != nil {
			continue
		}
		c := e.Data.Credentials
		uid := string(c.UserID)
		var s string
		if json.Unmarshal(c.UserID, &s) == nil {
			uid = s // stored as a string
		}
		if uid == "" || c.PassToken == "" {
			continue
		}
		out = append(out, Account{
			EntryID: e.EntryID, Title: e.Title, Region: e.Data.Region,
			UserID: uid, PassToken: c.PassToken,
		})
	}
	if len(out) == 0 {
		return nil, errors.New("no Xiaomi Cloud Camera account configured in Home Assistant")
	}
	return out, nil
}

// Find returns the account with entryID, or the first one if entryID is "".
func Find(accounts []Account, entryID string) (*Account, error) {
	for i := range accounts {
		if entryID == "" || accounts[i].EntryID == entryID {
			return &accounts[i], nil
		}
	}
	return nil, fmt.Errorf("account %s not found", entryID)
}
