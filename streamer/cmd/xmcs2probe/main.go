// Command xmcs2probe is the phase-2 proof of concept: it asks the Xiaomi cloud for a camera's
// P2P parameters, connects through the CS2 servers (no LAN access) and saves the first video
// frames to a file.
//
// Without environment variables it asks for the account and password on the terminal
// (with captcha and two-step verification). Alternatively, credentials come from environment
// variables, never from flags, so they do not end up in the shell history:
//
//	XIAOMI_USER_ID     numeric Xiaomi account id
//	XIAOMI_PASS_TOKEN  passToken of a logged-in session
//
// Secrets, the DID and public addresses are masked in the output.
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"time"

	"github.com/AlexxIT/go2rtc/pkg/xiaomi"
	"golang.org/x/term"

	"github.com/leoledmag/ha-xiaomi-cloud-camera/streamer/pkg/cs2"
	"github.com/leoledmag/ha-xiaomi-cloud-camera/streamer/pkg/micloud"
	"github.com/leoledmag/ha-xiaomi-cloud-camera/streamer/pkg/miss"
)

func main() {
	var (
		region     = flag.String("region", "de", "cloud region: cn, de, i2, ru, sg, us")
		did        = flag.String("did", "", "Xiaomi device id of the camera; without it, list the cameras")
		quality    = flag.String("quality", "sd", "hd, sd or auto")
		audio      = flag.Bool("audio", false, "also ask for audio")
		out        = flag.String("out", "", "file for the raw video (Annex B, .h265 or .h264)")
		packets    = flag.Int("packets", 300, "number of media packets to read")
		timeout    = flag.Duration("timeout", 25*time.Second, "handshake timeout")
		lanHost    = flag.String("lan", "", "connect on the LAN to this camera IP instead (go2rtc method), to compare")
		decodeOnly = flag.Bool("decode-init", false, "only decode an init string read from stdin")
		verbose    = flag.Bool("v", false, "log every CS2 message (types and sizes, masked addresses)")
		logout     = flag.Bool("logout", false, "delete the saved session and exit")
	)
	flag.Parse()
	log.SetFlags(log.Ltime | log.Lmicroseconds)
	if *verbose {
		cs2.Logf = log.Printf
	}

	if *logout {
		if path, err := tokenPath(); err == nil {
			_ = os.Remove(path)
			fmt.Println("saved session deleted:", path)
		}
		return
	}

	if *decodeOnly {
		if err := decodeInit(); err != nil {
			log.Fatal(err)
		}
		return
	}
	if err := run(*region, *did, *quality, *audio, *out, *packets, *timeout, *lanHost); err != nil {
		log.Fatal(err)
	}
}

func decodeInit() error {
	line, err := bufio.NewReader(os.Stdin).ReadString('\n')
	if err != nil && line == "" {
		return err
	}
	init, err := cs2.ParseInitString(strings.TrimSpace(line))
	if err != nil {
		return err
	}
	fmt.Printf("servers: %v\ncrypt key present: %v (length %d)\n", init.Servers, init.Key != "", len(init.Key))
	return nil
}

func run(region, did, quality string, audio bool, out string, packets int, timeout time.Duration, lanHost string) error {
	cloud, err := login()
	if err != nil {
		return fmt.Errorf("login: %w", err)
	}

	if did == "" {
		return listCameras(cloud, region)
	}

	log.Printf("2/5 miss_get_vendor for did %s", micloud.Mask(did))
	v, err := micloud.GetVendor(cloud, region, did)
	if err != nil {
		return err
	}
	log.Printf("    vendor %s, p2p_id %s, init_string %s",
		micloud.VendorName(v.Vendor), micloud.Mask(v.P2PID), maskInit(v.InitString))
	if v.Vendor != micloud.VendorCS2 {
		return fmt.Errorf("the cloud chose vendor %s; this PoC only implements CS2", micloud.VendorName(v.Vendor))
	}

	var conn *cs2.Conn
	if lanHost != "" {
		log.Printf("3/5 CS2 LAN handshake with %s", lanHost)
		conn, err = cs2.DialLAN(lanHost, "")
	} else {
		conn, err = dialRemote(v, timeout)
	}
	if err != nil {
		return err
	}
	defer conn.Close()

	log.Printf("4/5 MISS login and start (%s, audio %v)", quality, audio)
	client, err := miss.Login(conn, miss.Keys{
		ClientPublic: v.ClientPublic, ClientPrivate: v.ClientPrivate,
		DevicePublic: v.DevicePublic, Sign: v.Sign,
	})
	if err != nil {
		return err
	}
	if err = client.StartMedia(quality, audio); err != nil {
		return err
	}
	defer func() { _ = client.StopMedia() }()

	return readMedia(client, out, packets)
}

// login uses, in order: the environment variables, the session saved by a previous run, and
// the account and password. After a password login the session is saved, so Xiaomi does not
// send a new verification code on every run (it limits how many it sends per day).
func login() (*xiaomi.Cloud, error) {
	cloud := xiaomi.NewCloud("xiaomiio")

	userID, passToken := os.Getenv("XIAOMI_USER_ID"), os.Getenv("XIAOMI_PASS_TOKEN")
	if userID != "" && passToken != "" {
		log.Printf("1/5 cloud login with token from environment (user %s)", micloud.Mask(userID))
		return cloud, cloud.LoginWithToken(userID, passToken)
	}

	if t, err := loadToken(); err == nil {
		log.Printf("1/5 cloud login with the saved session (user %s)", micloud.Mask(t.UserID))
		if err = cloud.LoginWithToken(t.UserID, t.PassToken); err == nil {
			saveToken(cloud) // Xiaomi may rotate the passToken
			return cloud, nil
		}
		log.Printf("    saved session no longer valid (%v); asking for the password", err)
		cloud = xiaomi.NewCloud("xiaomiio")
	}

	if err := loginInteractive(cloud); err != nil {
		return nil, err
	}
	saveToken(cloud)
	return cloud, nil
}

type savedToken struct {
	UserID    string `json:"user_id"`
	PassToken string `json:"pass_token"`
}

func tokenPath() (string, error) {
	dir, err := os.UserConfigDir()
	if err != nil {
		return "", err
	}
	return filepath.Join(dir, "xmcs2probe", "session.json"), nil
}

func loadToken() (*savedToken, error) {
	path, err := tokenPath()
	if err != nil {
		return nil, err
	}
	b, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var t savedToken
	if err = json.Unmarshal(b, &t); err != nil || t.UserID == "" || t.PassToken == "" {
		return nil, errors.New("invalid saved session")
	}
	return &t, nil
}

func saveToken(cloud *xiaomi.Cloud) {
	userID, passToken := cloud.UserToken()
	path, err := tokenPath()
	if err != nil || userID == "" || passToken == "" {
		return
	}
	b, _ := json.Marshal(savedToken{UserID: userID, PassToken: passToken})
	if err = os.MkdirAll(filepath.Dir(path), 0o700); err == nil {
		err = os.WriteFile(path, b, 0o600)
	}
	if err != nil {
		log.Printf("    could not save the session: %v", err)
		return
	}
	log.Printf("    session saved in %s (delete it, or run with -logout, to forget it)", path)
}

// loginInteractive asks for the account and password on the terminal (the password is not
// shown), and for the captcha or the verification code when Xiaomi requires them.
func loginInteractive(cloud *xiaomi.Cloud) error {
	in := bufio.NewReader(os.Stdin)
	ask := func(prompt string) string {
		fmt.Print(prompt)
		line, _ := in.ReadString('\n')
		return strings.TrimSpace(line)
	}

	user := ask("Xiaomi account (email, phone or id): ")
	fmt.Print("Password (not shown): ")
	pass, err := term.ReadPassword(int(os.Stdin.Fd()))
	fmt.Println()
	if err != nil {
		return err
	}
	log.Printf("1/5 cloud login for %s", micloud.Mask(user))

	err = cloud.Login(user, string(pass))
	for i := 0; err != nil && i < 5; i++ {
		var le *xiaomi.LoginError
		if !errors.As(err, &le) {
			return err
		}
		switch {
		case le.Captcha != nil:
			const name = "xiaomi-captcha.jpg"
			if werr := os.WriteFile(name, le.Captcha, 0o600); werr != nil {
				return werr
			}
			err = cloud.LoginWithCaptcha(ask("Xiaomi asks for a captcha: open " + name + " and type the text: "))
		case le.VerifyPhone != "" || le.VerifyEmail != "":
			target := le.VerifyPhone + le.VerifyEmail
			err = cloud.LoginWithVerify(ask("Xiaomi sent a code to " + target + ". Code: "))
		default:
			return err
		}
	}
	return err
}

func listCameras(cloud *xiaomi.Cloud, region string) error {
	ownID, _ := cloud.UserToken()
	cams, err := micloud.GetCameras(cloud, region, ownID, func(e error) { log.Printf("warning: %v", e) })
	if err != nil {
		return err
	}
	if len(cams) == 0 {
		return fmt.Errorf("no cameras in region %q; try another -region (cn, de, i2, ru, sg, us)", region)
	}
	fmt.Println("Cameras (run again with -did <did>):")
	for _, c := range cams {
		owner := "own"
		if c.Shared {
			owner = "shared"
		}
		fmt.Printf("  did %-12s  %-22s  online %-5v  %-6s  %s\n", c.DID, c.Model, c.IsOnline, owner, c.Name)
	}
	return nil
}

func dialRemote(v *micloud.VendorInfo, timeout time.Duration) (*cs2.Conn, error) {
	init, err := cs2.ParseInitString(v.InitString)
	if err != nil {
		return nil, err
	}
	devID, err := cs2.ParseDID(v.P2PID)
	if err != nil {
		return nil, err
	}
	log.Printf("3/5 CS2 remote handshake with %s via %v (crypt key: %v)", devID.Masked(), init.Servers, init.Key != "")

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()
	return cs2.DialRemote(ctx, cs2.RemoteOptions{DID: devID, Init: init, Timeout: timeout})
}

func readMedia(client *miss.Client, out string, packets int) error {
	var f *os.File
	if out != "" {
		var err error
		if f, err = os.Create(out); err != nil {
			return err
		}
		defer f.Close()
	}

	log.Printf("5/5 reading %d media packets", packets)
	counts := map[uint32]int{}
	var bytes int
	start := time.Now()
	for i := 0; i < packets; i++ {
		pkt, err := client.ReadPacket()
		if err != nil {
			return err
		}
		counts[pkt.CodecID]++
		if pkt.CodecID == miss.CodecH264 || pkt.CodecID == miss.CodecH265 {
			bytes += len(pkt.Payload)
			if f != nil {
				if _, err = f.Write(pkt.Payload); err != nil {
					return err
				}
			}
		}
		if i == 0 {
			log.Printf("    first packet after %s: codec %s", time.Since(start).Round(time.Millisecond), codecName(pkt.CodecID))
		}
	}
	elapsed := time.Since(start).Seconds()
	for id, n := range counts {
		log.Printf("    %s: %d packets", codecName(id), n)
	}
	log.Printf("OK: %d video bytes in %.1f s (%.0f kbit/s)", bytes, elapsed, float64(bytes)*8/1000/elapsed)
	if f != nil {
		log.Printf("saved to %s (try: ffplay %s)", out, out)
	}
	return nil
}

func codecName(id uint32) string {
	switch id {
	case miss.CodecH264:
		return "H264"
	case miss.CodecH265:
		return "H265"
	case miss.CodecPCMA:
		return "PCMA"
	case miss.CodecPCMU:
		return "PCMU"
	case miss.CodecPCM:
		return "PCM"
	case miss.CodecOPUS:
		return "OPUS"
	}
	return fmt.Sprintf("codec(%d)", id)
}

// maskInit shows the length of the init string, never its key.
func maskInit(s string) string {
	if s == "" {
		return "(none)"
	}
	server, key, _ := strings.Cut(s, ":")
	return fmt.Sprintf("%d chars + key of %d chars", len(server), len(key))
}
