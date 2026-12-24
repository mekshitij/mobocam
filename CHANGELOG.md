# Changelog

## 0.1.2 — Android setup and release privacy checks

- Added certificate key identifiers for strict TLS clients, including Python 3.13,
  and migration of older local certificates while preserving pairing links.
- Added fork-safe CI, a protected maintainer release workflow, SignPath support,
  Windows publisher/timestamp verification and checksums generated after signing.
- Added contribution/release documentation, pull-request guidance and Dependabot.
- Added Android Chrome setup alongside iPhone Safari and generic phone UI text.
- Recognize Android RNDIS/USB NCM tethering interfaces and share native discovery across Windows launchers.
- Added an Android mobile-emulation workflow using synthetic video; physical Android validation remains separate.
- Removed personal session observations and development run reports from public documentation.
- Reject profile paths, identity dumps, service tokens, recordings and test-output folders in releases.
- Restrict wheel and frozen browser assets to the explicit reviewed file list.
- Inspect frozen entry scripts as well as application modules for absolute build filenames.

## 0.1.1 — Windows executable release candidate

- Added a portable Windows x64 executable with bundled Python, runtime
  dependencies, browser assets and complete third-party license notices.
- Double-clicking opens the PC dashboard; relaunching an existing instance
  checks its saved private identity before reopening it.
- Added native Windows network discovery without PowerShell or external tools.
- Kept certificates and pairing identities in per-user application data,
  independent of the executable location.
- Added pinned build tools, Windows build CI and isolated executable smoke tests.
- Fixed idle Windows selector waits delaying console shutdown.

## 0.1.0 — release candidate

- Added a local PC studio with confirmed camera switching, quality, pause/resume,
  stop/restart, microphone mute and capability-driven lens/exposure controls.
- Added shared mirror, rotation and fit/crop output settings.
- Added software output brightness, contrast, saturation and digital crop controls
  that also work when Safari exposes no native lens controls.
- Made PC preview independent of OBS; up to four receivers can connect.
- Added bounded reconnect, per-receiver sessions, role-separated PC authorization,
  bounded in-flight commands and cleanup for cancellation/disconnection.
- Fixed late camera permission results retaining tracks after Stop, stale
  negotiations replacing newer peers, and non-finite/malformed command values.
- Added persistent private-state migration, atomic identity writes, state locking,
  QR pairing and stable bookmarks across server restarts.
- Added MIT licensing, Python packaging, developer documentation, automated tests,
  dependency checks and an allowlisted source archive builder.

Physical Safari hardware controls and sustained iPhone 4K still need validation.
No source repository or package has been published as part of this preparation.
