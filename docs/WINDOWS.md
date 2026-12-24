# Standalone Windows distribution

## Run MoboCam

1. Download `MoboCam-0.1.2-windows-x64.exe` from the project's release assets,
   or extract the portable ZIP and run `MoboCam.exe`.
2. Double-click it as your normal Windows user. Python, Node, pip, PowerShell
   scripts and administrator access are not needed to run the EXE.
3. Leave its console open. The dashboard opens at <http://localhost:8080/control>.
4. Scan the dashboard's certificate QR on the phone and follow the certificate
   trust instructions. Then scan the camera QR, grant permission and tap Start.
5. Copy the dashboard's OBS link into an OBS Browser Source.

Ctrl+C stops MoboCam. Double-clicking again reopens a matching running instance.
Camera and OBS links are private; share the executable, never your pairing links
or private runtime directory. To upgrade, stop the previous instance and run
the new executable as the same Windows user. Its pairing state is preserved.

The default state directory is `%LOCALAPPDATA%\MoboCam`. The EXE extracts its
bundled runtime to a temporary directory while running; it is a portable single
download, not a zero-write application. Do not place private state inside source
or release archives. Removing the EXE does not remove your saved identity.

Firewall permission may be required for the intended local network. MoboCam
does not create firewall rules, forward router ports or change certificate trust
on the PC. iPhone USB operation needs Apple Devices/drivers and Personal
Hotspot; Android uses USB tethering (see PHONES.md). The EXE cannot turn a browser
into a direct USB camera driver.
Keep the phone browser foregrounded and the phone unlocked. OBS is a separate application.

The build targets Windows 10/11 x64. Validate each candidate on clean Windows installations, including
relocation and a process PATH without Python or Node, before expanding support claims. Windows ARM64 and 32-bit
Windows are not supported build targets.

## Signing and verification

Local executables are **unsigned**. Release manifests record verified signing
status for approved service-signed builds. Windows SmartScreen may display a
publisher/reputation warning. Check the source and SHA-256 against a trusted
release; do not disable antivirus or SmartScreen. Before publishing a stable
public release, obtain appropriate Windows code signing, sign and timestamp the
EXE, then regenerate its manifest/checksums and portable ZIP and retest those
exact signed bytes. No certificate or signing credential is included here.

`SHA256SUMS` covers the downloadable artifacts. Hashes detect changes; they do
not establish a publisher identity unless obtained from a trusted channel.

```powershell
Get-FileHash .\MoboCam-0.1.2-windows-x64.exe -Algorithm SHA256
.\MoboCam-0.1.2-windows-x64.exe --version
.\MoboCam-0.1.2-windows-x64.exe --licenses
```

Optional flags include `--no-open`, `--ip <computer-ip>`, `--http-port 8080`,
`--https-port 8443`, `--state-dir <private-folder>` and `--reset-links`.
Run `--help` for details. Port conflicts and startup errors remain visible in
the console. `--reset-links` invalidates old pairing links and requires the app
to be stopped first.

## Build from source

Build on Windows x64 with Python 3.13 x64. The pinned build uses CPython
3.13.13 and PyInstaller 6.22.3. These are maintainer requirements; users running
the downloaded EXE do not need Python. Use a clean build environment:

```powershell
py -3.13 -m venv .build-venv
.\.build-venv\Scripts\python -m pip install -r requirements.lock -r requirements-windows-build.lock
.\.build-venv\Scripts\python -m pip install --no-deps .
.\.build-venv\Scripts\python tools\build_windows.py
.\.build-venv\Scripts\python tools\smoke_windows.py dist\MoboCam-0.1.2-windows-x64.exe
.\.build-venv\Scripts\python tools\package_release.py
.\.build-venv\Scripts\python tools\verify_artifacts.py
```

The builder packages the installed project, so reinstall it after source edits.
It embeds all browser assets and combines project, CPython, dependency,
PyInstaller and OpenSSL notices. It never reads your live camera state directory.
The portable ZIP includes these notices alongside the EXE; `--licenses` exposes
them from the single-file download. Maintainers should rerun dependency audits
and review all final archive members immediately before publishing.

The smoke test copies the EXE to an independent directory with spaces and runs
it on separate loopback ports with no Python or Node executable on its PATH.
It checks startup, assets, trusted TLS, authenticated role sockets, graceful
shutdown and stable pairing after restart. It does not prove physical Android/iPhone video,
OBS compatibility or operation on a clean Windows installation.

Pull-request CI produces unsigned candidates. The separate, manually invoked
release workflow can use approved SignPath signing and creates a draft release
by default. See GITHUB_SETUP.md and CODE_SIGNING.md for service enrollment,
environment approval, final-signature verification and release permissions.
