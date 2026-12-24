# MoboCam

Your Android or iPhone camera, controlled from your PC and streamed locally to OBS.

MoboCam serves an HTTPS camera page to Safari on iPhone or Chrome on Android and a control dashboard on the
computer. Video and optional audio travel directly between browsers over WebRTC;
the Python server relays signaling and controls. No CDN, external ICE server,
analytics, account or phone app is used. Source installation needs internet
access for Python dependencies; the Windows EXE bundles them. Camera HTTPS
requires a locally trusted certificate.

This is the source for the 0.1.2 release candidate. See the validation and
browser limitations below before publishing claims about device support.

## Quick start

**Windows x64: download `MoboCam-0.1.2-windows-x64.exe` from this project's
release assets and double-click it. No Python or Node installation is required.**
The PC dashboard opens automatically at <http://localhost:8080/control>.
Keep the console open; Ctrl+C stops the server. A second launch reopens the
dashboard when it matches the running app's private identity. Use the dashboard's
QR codes for phone setup and its private viewer link for OBS. OBS is installed
separately. Local builds are unsigned; release notes and the JSON manifest state
whether a release is signed. Windows may display a reputation warning. Verify the publisher/source and SHA-256;
do not disable Windows security. See [Windows distribution](docs/WINDOWS.md).

### Run from source

Requires Python 3.11+, current Safari on iPhone or Chrome on Android, and OBS with Browser Source.

```console
python -m venv .venv
# Windows:
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install .
.venv\Scripts\mobocam --open
# macOS / Linux:
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install .
.venv/bin/mobocam --open
```

On Windows, `Start-MoboCam.cmd` performs first-time installation in a private
project-local environment, detects physical Wi-Fi/Ethernet/phone USB adapters, then opens
the dashboard. It needs internet access only for the initial package install.
Use `Start-MoboCam-USB.cmd` to require a USB tethering interface. Keep the launcher
console open; Ctrl+C stops MoboCam. The launcher changes execution policy only
for its own PowerShell process. `Open-MoboCam.cmd` opens an already-running app.

If automatic hostname discovery finds the wrong network interface, supply the
computer's actual local address with `--ip <computer-ip>`. Multiple addresses
can follow `--ip`, for example Wi-Fi and USB tethering addresses. Do not use the
phone's gateway address or forward the app's ports on your router.

Open **http://localhost:8080/control on the computer**. Scan a camera QR code on
the phone, tap Start camera there once and grant permission. The PC cannot
bypass phone camera/microphone permission or initiate first capture remotely.

## Features

- PC control of front/rear selection, quality, pause/resume, stop/restart after
  initial phone permission, and microphone mute when a microphone was enabled.
- Zoom, torch, focus, exposure, white balance and other camera controls appear
  only when the selected camera/browser advertises those capabilities.
- Mirror, rotation and fit/crop controls affect OBS and all previews.
- Output brightness, contrast, saturation and digital crop work as software
  adjustments even when the browser exposes no physical lens/exposure controls.
- Independent muted PC preview and OBS receiver; up to four receivers in total.
- 720p30, 1080p30/60 and exact-size 4K30 capture requests; received dimensions and
  decoded frame rate are shown separately from capture settings.
- Local QR setup, persistent access links, bounded reconnect, and phone controls
  that minimize without interrupting capture.

## HTTPS on your phone

The dashboard's certificate QR downloads the public local CA certificate. Before
trusting it, compare its SHA-256 fingerprint with the one shown on your PC.
For iPhone Safari, install the profile in Settings → General → VPN & Device Management, then enable
full trust under General → About → Certificate Trust Settings. The new profile
is named **MoboCam Local CA**; an older installation's identity may still be named
**Local Camera CA**. Managed phones may restrict profile installation.

For Android Chrome, download the CA certificate and install it through Android
Settings using **Install a certificate → CA certificate**. Verify the fingerprint
before trusting it; menus vary by device. See [phone setup](docs/PHONES.md) for
Android/iPhone steps, USB tethering and support limits.

Certificates expire after 30 days. A changed address set or near-expiry
certificate creates a new CA and requires new trust. The CA signing private key
is discarded; only the leaf server key remains private in the runtime directory.
Remove the phone's certificate profile when you stop using this installation.

## PC controls and OBS

Keep “Allow controls from this PC” enabled on the phone to use remote controls.
Stop releases camera and microphone tracks. Pause sends black video while the
capture device remains active; the camera privacy indicator may remain lit.
Hardware controls depend on the browser and phone, not just the native Camera
app. Unsupported controls are hidden, failed changes show errors, and reported
settings are read back from the phone. No digital zoom is presented as optical
zoom. Front/rear changes may briefly interrupt video and can require another
permission gesture on some browsers.

Paste the dashboard's private OBS link into a Browser Source. Set its dimensions
to 1920 × 1080 or 3840 × 2160 for 4K. Enable “Control audio via OBS” if using the
phone microphone. Use headphones to avoid feedback. For a 4K output, also set
OBS canvas/output resolution and recording/streaming settings appropriately.
Capture at 4K does not prove that WebRTC delivered 4K: use the received-resolution
readout. Add `?stats=1` before `#` in a viewer link for a visible diagnostic overlay.
Each receiver adds a direct connection and can increase phone encoding load.
Disable the PC preview when prioritizing quality or battery life for OBS. Lower
presets allow normal WebRTC adaptation; received resolution can ramp up after
connection or fall when bandwidth/encoding resources are constrained.

## Local network and USB

The phone and computer must have direct local connectivity. Firewalls need to
allow the chosen Python executable, TCP 8080/8443 and direct WebRTC UDP traffic
on the intended network. Guest Wi-Fi isolation and VPN policy can block this.
The app does not disable firewalls, change routes or open public router ports.

Wired use means **USB Personal Hotspot networking**, not a USB webcam driver.
For Android, enable USB tethering with a data-capable cable; the Windows launcher
recognizes RNDIS and USB NCM network adapters. For iPhone on Windows, this requires
Apple Devices or iTunes, a data-capable cable, phone
trust and Personal Hotspot. Driver installation can require a Windows restart.
Supply the computer's USB interface address with `--ip`. To verify a cable-only
path, test with competing Wi-Fi routes disconnected while keeping USB tethering enabled. WebRTC may
otherwise choose another direct interface. Hotspot can also provide cellular
internet to unrelated computer apps, which may use data.

## Saved links and private data

Use Safari Share → Add to Home Screen on iPhone, or the Chrome menu on Android,
to save the camera as MoboCam. Access links
survive server restarts. If the computer IP changes, restart MoboCam and scan the
updated QR. A fixed local IP reservation in your router can avoid address changes.

The default runtime location is the platform's user data directory, outside the
source tree. `--state-dir` overrides it. Never publish that directory: it contains
access tokens and a server private key. Only loopback clients can open the PC
dashboard, pairing API, QR images and controller socket. Anyone who can use your
computer account can access those local controls. Anyone holding a camera or
viewer URL can occupy that role; keep links private. Up to four PC controllers
are allowed and command results are correlated independently.

Stop MoboCam and run `mobocam --reset-links` to revoke saved links. Use the same
`--state-dir` if you chose a custom one. A state lock prevents two servers from
silently replacing the same identity. Logs do not include access URLs by default.

## Development and validation

```console
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -m build
```

See `docs/VALIDATION.md` for repeatable checks and
the physical-device checklist. Passing synthetic camera tests does not establish
physical phone hardware support or sustained 4K performance. No claim is made that the
application is free of all bugs. Keep the browser foregrounded and the phone unlocked;
backgrounding, OS interruptions or permission revocation can stop capture.

## License

MIT. See [LICENSE](LICENSE). Dependency licenses are separate.

## Contribute and release

Fork the repository and open a pull request. CI checks Python, browser behavior,
dependencies, release privacy and the Windows EXE. Maintainers review contributions
and use the separate Publish MoboCam workflow to create a draft release after
checks and approval. Versions and asset names come from project metadata.

[Contribution guide](CONTRIBUTING.md) · [GitHub setup](docs/GITHUB_SETUP.md) ·
[Code signing policy](docs/CODE_SIGNING.md)

References: [Safari Home Screen shortcuts](https://support.apple.com/guide/iphone/bookmark-a-website-iph42ab2f3a7/ios),
[Apple USB Personal Hotspot](https://support.apple.com/en-us/111785),
[browser camera capabilities](https://developer.mozilla.org/en-US/docs/Web/API/MediaStreamTrack/getCapabilities).
