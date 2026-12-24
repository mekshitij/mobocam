# Validation guide

This document describes repeatable checks and support limits. Personal device
sessions, local run reports, identities, screenshots and recordings do not belong
in the repository or its release packages.

## Automated checks

Run the commands in CONTRIBUTING.md in an isolated development environment.
Python tests cover authorization, Host/Origin policy, role separation, protocol
validation, independent receivers, command correlation, cancellation, state
locking, identity migration and certificate correctness.

Browser tests use synthetic video and mock hardware capabilities. They exercise
camera lifecycle, received video, parallel preview/receiver connections, remote
controls, reconnect and cancellation. They do not establish physical Android/iPhone
hardware support or microphone behavior. Browser test contexts bypass certificate
trust; the Python TLS integration checks must also pass with certificate and
hostname validation enabled.

For Windows, run tools/verify_windows.py and tools/smoke_windows.py on the exact
EXE intended for distribution, as described in WINDOWS.md. Test relocation,
startup without Python or Node on the child PATH, bundled assets, trusted HTTPS,
role sockets, saved pairing across restarts and graceful console shutdown.

Run tools/package_release.py and tools/verify_artifacts.py after building all
downloads. Review source, wheel, tarball, portable ZIP and frozen archive members,
including embedded Python code and metadata. Re-run dependency audits before
publishing. Checks and hashes supplement review; they do not prove an absence
of vulnerabilities or establish publisher identity.

## Device support checklist

- Validate Android Chrome and iPhone Safari certificate trust and explicit camera/microphone consent.
- Check every hardware control advertised by the selected camera/browser.
- Test microphone mute, audio levels and synchronization in actual OBS recordings.
- Verify the OBS Chromium engine itself, not only a desktop Chromium receiver.
- Measure received resolution, sustained frame rate, latency and thermal behavior.
  Requested capture dimensions do not establish received 4K video.
- Test USB tethering with the correct drivers and phone Wi-Fi disabled to confirm
  a cable-only route. Browser camera access is not a direct USB video interface.
- Test backgrounding, screen locking, permission revocation and interruptions.
- Run the CI operating-system/Python matrix and test the EXE on clean Windows
  installations; PATH isolation alone is not a substitute for clean-machine tests.

Keep the phone browser foregrounded and the phone unlocked. Support depends on the device,
browser, local network and OBS version. The Windows build targets x64 and is
unsigned unless the release explicitly states otherwise. Treat the project as
a release candidate until device-specific checks are completed and documented
without personal session data.
