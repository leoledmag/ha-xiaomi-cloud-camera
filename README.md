<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.png">
    <img src="assets/logo.png" alt="Xiaomi Cloud Camera (unofficial)" width="420">
  </picture>
</p>

<p align="center"><b>English</b> · <a href="README.es.md">Español</a></p>

<h1 align="center">Xiaomi Cloud Camera for Home Assistant</h1>

<p align="center">
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg" alt="HACS"></a>
  <a href="https://github.com/leoledmag/ha-xiaomi-cloud-camera/releases"><img src="https://img.shields.io/github/v/release/leoledmag/ha-xiaomi-cloud-camera" alt="Release"></a>
  <a href="https://github.com/leoledmag/ha-xiaomi-cloud-camera/actions/workflows/validate.yml"><img src="https://github.com/leoledmag/ha-xiaomi-cloud-camera/actions/workflows/validate.yml/badge.svg" alt="Validate"></a>
  <a href="https://github.com/leoledmag/ha-xiaomi-cloud-camera/actions/workflows/tests.yml"><img src="https://github.com/leoledmag/ha-xiaomi-cloud-camera/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/leoledmag/ha-xiaomi-cloud-camera" alt="License"></a>
</p>

Xiaomi / Mi Home cameras in Home Assistant **through the Xiaomi cloud**, like in the app:
controls, status and **remote live video**, even when the camera is on another network.

> [!WARNING]
> **Unofficial project.** Not affiliated with, authorised or endorsed by Xiaomi. Only use it with
> your own devices and account. Xiaomi may change its API without notice.

User interface available in 15 languages: English, Spanish, German, French, Italian, Dutch,
Portuguese (Portugal and Brazil), Polish, Russian, Ukrainian, Czech, Swedish and Chinese
(Simplified and Traditional).

## Contents

- [Features](#features)
- [Installation](#installation)
- [Configuration](#configuration)
- [Live video](#live-video)
- [Tested models](#tested-models)
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)
- [Privacy and security](#privacy-and-security)
- [Development](#development)
- [Credits and license](#credits-and-license)

## Features

| Feature | Status |
|---|---|
| Sign in from the UI (user and password, region) | ✅ |
| Captcha and two-step verification (SMS or email) | ✅ |
| Automatic session renewal; asks for the password if it expires | ✅ |
| Your own cameras **and cameras shared with you** | ✅ |
| One device per camera (model, firmware, cloud status) | ✅ |
| Entities generated from the model's MIoT specification | ✅ switches, selects, numbers, texts, sensors, buttons |
| Remote live video (Xiaomi P2P/relay) **without add-on** | ✅ original H.265, no audio |
| Remote live video with the **Xiaomi Cloud Streamer** add-on | ✅ H.264 + AAC, plays in every browser |
| Still image | ✅ from the live video, or the latest motion event thumbnail |
| Google Home / Alexa cloud stream | ⚠️ Experimental: only if Xiaomi allows it for your account and model |
| Downloadable diagnostics (no tokens or personal data) | ✅ |

Example entities for the **Mi Camera 2K Magnetic Mount** (`isa.camera.hlc7`): power, night
vision (Off/On/Auto), time watermark, recording mode, image flip, status light, motion
detection, alarm interval, sensitivity, detection schedule, SD card status and space.

## Installation

Requirements: Home Assistant **2025.1** or later (the integration logo shows from 2026.3).

### HACS (recommended)

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leoledmag&repository=ha-xiaomi-cloud-camera&category=integration)

1. Click the button above, or in HACS → ⋮ → *Custom repositories* add
   `https://github.com/leoledmag/ha-xiaomi-cloud-camera` with the **Integration** category.
2. Install **Xiaomi Cloud Camera** and restart Home Assistant.

### Manual

1. Download `xiaomi_cloud_camera.zip` from the [latest release](https://github.com/leoledmag/ha-xiaomi-cloud-camera/releases/latest).
2. Unzip it into `config/custom_components/xiaomi_cloud_camera/`.
3. Restart Home Assistant.

## Configuration

[![Add integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=xiaomi_cloud_camera)

1. *Settings → Devices & services → Add integration → Xiaomi Cloud Camera*.
2. Enter your Xiaomi email, phone or ID, the password and the **server region** (the same as in
   the Xiaomi Home app: `de` for Europe, `cn` for China, etc.).
3. If Xiaomi asks, solve the captcha and/or enter the code sent by SMS or email.

**The password is not stored.** Only the session tokens are kept in Home Assistant's storage.
Identifiers are masked in the logs.

### Options

*Settings → Devices & services → Xiaomi Cloud Camera → Configure*.

| Option | Default | Description |
|---|---|---|
| Polling interval | 60 s | How often properties are read (one request for all cameras). Very low values may temporarily block the account. |
| Video source | Automatic | See [Live video](#live-video). |
| Streaming service URL template | `rtsp://127.0.0.1:8655/{stream}` | Add-on only. `{stream}` is the camera id (SD) or the id followed by `_hd` (HD). Also `{did}`, `{model}`, `{quality}`. |
| Quality | SD | `sd`, `hd` or `auto` (= HD). |

## Live video

The integration connects to the camera like the Xiaomi Home app: over **P2P** when possible, or
through **Xiaomi's relay servers** when your network does not allow it (for example behind
symmetric NAT). It only connects while someone is watching.

| Video source | Needs | Video | Audio | Browsers |
|---|---|---|---|---|
| **Automatic** | — | The add-on when it is running; otherwise built-in; the Google/Alexa cloud if the camera is not compatible | | |
| **Built-in** (`native`) | Nothing | Original H.265 | ❌ | Safari, recent Chrome/Edge, Home Assistant app. **Not Firefox.** |
| **Add-on** (`streamer`) | Home Assistant OS or Supervised | H.264 | ✅ AAC | All |
| **Cloud** (`cloud`) | Xiaomi allowing it | Depends on Xiaomi | — | — |
| **No video** (`none`) | — | Event thumbnails only | | |

### Why install the add-on?

The built-in video works without installing anything else, but it delivers the video as the
camera sends it. The **Xiaomi Cloud Streamer** add-on improves the experience:

| | Built-in | With the add-on |
|---|---|---|
| Plays in every browser (Firefox too), on Chromecast, dashboards, NVRs… | ❌ only with H.265 support | ✅ H.264 |
| Audio | ❌ | ✅ AAC |
| Load on Home Assistant | The camera connection runs inside Home Assistant | In a separate process (go2rtc + ffmpeg); if it fails, Home Assistant is not affected |
| Watch from VLC or another NVR on your network | ❌ | ✅ optional (RTSP) |
| Requirements | None | Home Assistant OS or Supervised; more CPU for the conversion (especially HD) |

**Why:** Xiaomi cameras send H.265 video and G.711 audio, which most browsers cannot play. The
add-on converts them to H.264 + AAC, a format every player understands. With the video source
set to *Automatic*, the integration uses it as soon as it is running.

### Xiaomi Cloud Streamer add-on

[![Add add-on repository](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fleoledmag%2Fha-xiaomi-cloud-camera)

1. Install and set up the integration first.
2. Click the button above, or in *Settings → Add-ons → Add-on store → ⋮ → Repositories* add
   `https://github.com/leoledmag/ha-xiaomi-cloud-camera`.
3. Install **Xiaomi Cloud Streamer** (the first time it builds; it takes a few minutes) and start it.

It reuses the integration's session (no need to sign in again) and converts the video to
H.264 + AAC. HD (2K) conversion needs quite a lot of CPU; on a Raspberry Pi use SD. More in
[`xiaomi_cloud_streamer/DOCS.md`](xiaomi_cloud_streamer/DOCS.md).

## Tested models

| Model | Name | Firmware | Controls | Remote video |
|---|---|---|---|---|
| `isa.camera.hlc7` | Mi Camera 2K (Magnetic Mount) | 4.5.6_0280 | ✅ | ✅ via relay |

Any camera with a published MIoT specification should get its entities. Remote video works with
cameras that use the **CS2** protocol. If you try another model,
[tell us how it went](https://github.com/leoledmag/ha-xiaomi-cloud-camera/issues/new?template=modelo.yml).

## Limitations

- **CS2 protocol only** for remote video. Cameras using other Xiaomi protocols (TUTK, Agora, MTP)
  have no video yet; the `stream_error` attribute says so.
- The built-in video has no audio or conversion: if your browser cannot play H.265, use the add-on.
- Destructive actions (such as formatting the SD card) are not exposed. Buttons for vendor
  functions are disabled by default.
- New cameras appear after reloading the integration (and restarting the add-on).
- One region per entry: if you have devices in several regions, add the integration once per region.

## Troubleshooting

<details>
<summary>No video</summary>

Check the camera entity attributes in *Developer tools → States*: `stream_origin` shows the source
in use and `stream_error` the reason for a failure. With the built-in video, try Chrome, Edge or
Safari (Firefox cannot play H.265) or install the add-on.
</details>

<details>
<summary>"Too many codes sent" when signing in</summary>

Xiaomi limits verification codes per day. Wait a few hours and try again.
</details>

<details>
<summary>Missing cameras</summary>

Your own cameras and those shared with you in the selected region are listed. Check that the
region matches the app and reload the integration.
</details>

<details>
<summary>How to report a bug</summary>

Enable debug logging for the integration, reproduce the problem and download the diagnostics.
Open an [issue](https://github.com/leoledmag/ha-xiaomi-cloud-camera/issues/new/choose) with them.
Check that no personal data is left.
</details>

## Privacy and security

- Requests only go to Xiaomi servers (`account.xiaomi.com`, `*.api.io.mi.com`, CS2 and relay
  servers) and to `miot-spec.org` (public specifications, none of your data).
- The built-in video is served only on `127.0.0.1`, with a random port and token.
- No telemetry.
- To report a security issue, follow [`SECURITY.md`](SECURITY.md).

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
pytest -q
ruff check . && ruff format --check .
```

The add-on service is written in Go, in [`streamer/`](streamer/README.md). The protocol is
documented in [`docs/cs2-protocol.md`](docs/cs2-protocol.md) (Spanish). Read
[`CONTRIBUTING.md`](CONTRIBUTING.md) before sending changes; contributions in English are welcome.

## Credits and license

**Apache 2.0** license. Based on the work of
[go2rtc](https://github.com/AlexxIT/go2rtc) (MIT),
[hass-xiaomi-miot](https://github.com/al-one/hass-xiaomi-miot) (Apache 2.0) and
[Xiaomi-cloud-tokens-extractor](https://github.com/PiotrMachowski/Xiaomi-cloud-tokens-extractor) (MIT).
Full attributions in [`NOTICE`](NOTICE). "Xiaomi", "Mi Home" and "Home Assistant" are
trademarks of their owners. This project's logo is original: it is inspired by the Xiaomi Home
colours but does not use the Xiaomi or Home Assistant logos.
