# Phone setup

MoboCam uses browser camera capture and WebRTC. The intended phone browsers are
Safari on iPhone and current Chrome on Android. No phone app or USB debugging is
required. Actual hardware controls and video presets depend on the phone/browser;
synthetic Chromium tests and Android mobile emulation do not establish physical
device support. Keep the browser foregrounded and the phone unlocked.

## Android with Chrome

1. Run MoboCam on the computer and open its PC dashboard.
2. Put the phone and PC on the same reachable local network, or enable Android
   USB tethering with a data cable. Scan the certificate QR on the dashboard.
3. Download the local CA certificate. Before trusting it, compare its SHA-256
   fingerprint with the value displayed on the PC.
4. Search Android Settings for **Install a certificate** or **CA certificate**.
   Choose **CA certificate**, select the downloaded certificate and complete
   Android's confirmation. Menu names vary by vendor and Android version;
   managed devices can prevent user CA installation. This is a CA certificate,
   not a VPN/app client certificate requiring a private key.
5. Open the camera QR link in Chrome. HTTPS must validate without a certificate
   warning. Grant camera permission and tap Start camera. Microphone capture
   requires a separate opt-in and permission.
6. Use PC controls and copy the dashboard's private viewer link into OBS.

Do not disable HTTPS validation or Chrome security. Installing a CA changes a
phone's trust settings: verify it first and remove it when no longer needed.
Browser trust behavior can differ; other Android browsers are not validated by
the Chrome-targeted workflow.

For USB, connect a data-capable cable and enable **USB tethering** in Android's
hotspot/tethering settings. Windows must expose a usable network adapter; RNDIS
and USB NCM adapter descriptions are recognized by the launcher. Drivers and
carrier/device restrictions can affect availability. Choose the PC-side USB
address in the dashboard. To establish a cable-only path, disconnect competing
Wi-Fi routes and verify the connection; tethering can provide cellular internet
to unrelated PC applications. No direct USB video or ADB connection is used.

## iPhone with Safari

Scan the certificate QR, verify its fingerprint, install the profile under
Settings > General > VPN & Device Management, then enable full trust under
General > About > Certificate Trust Settings. Scan the camera QR, grant Safari
permission and tap Start camera. Wired networking requires Apple Devices/drivers
on Windows and iPhone Personal Hotspot; it is a separate setup from Android USB
tethering.

## Save the camera link

On iPhone, use Safari Share > Add to Home Screen. On Android, use Chrome's menu
to add a Home screen shortcut or bookmark. Save the complete private camera link.
Links persist across restarts; scan a new QR after a PC address/certificate change.
Do not share camera links, viewer links or private runtime files publicly.

An upgrade from an older certificate format can regenerate the local CA to meet
strict TLS validation requirements. If that happens, remove the old MoboCam CA
from the phone, scan the certificate QR again, verify its fingerprint and install
the new CA. Pairing tokens are preserved; the app does not disable certificate
validation to retain an incompatible certificate.

References: [Google certificate settings](https://support.google.com/pixelphone/answer/2844832),
[Android tethering](https://support.google.com/android/answer/9059108),
[Android CA installation](https://arubanetworking.hpe.com/techdocs/VIA/oxygen/VIA%20User%20Guide/authentication/android-install-trusted-ca-and-user-certificates.html).
