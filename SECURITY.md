# Security policy

MoboCam is a single-user local-network application. It does not provide a
multi-user account boundary against other programs running under your computer
account. PC endpoints require loopback and camera/viewer/controller sockets use
distinct persistent random tokens. WebSocket origins are checked, message sizes
and rates are bounded, camera commands are allowlisted, and private URLs are not
written to access logs. Media uses browser WebRTC encryption and local host ICE
candidates with no public STUN/TURN configuration.

The public CA download is intentionally accessible on the selected local network.
Compare the certificate fingerprint on the phone with the trusted PC display
before installing it. Local TLS trust is powerful: remove the profile when the
installation is no longer needed. State files use owner-only POSIX modes and the
Windows user-data directory inherits account ACLs. Do not put state in a shared
or publicly served folder. The CA signing key is not retained.

Supported branch: the current 0.1.x release candidate. Browser and OS updates can
change camera support. Dependency audits identify known advisories, not every
possible flaw. No guarantee of a vulnerability-free release is made.

When this project is hosted on GitHub, enable private vulnerability reporting
before publication and use its Security → Report a vulnerability entry. If that
is unavailable, ask the maintainer for a private channel without including an
exploit or sensitive details publicly. Do not attach access.json, private keys,
phone profiles, live access links, SDP from real devices or production logs to
public issues. Include affected versions, a minimal reproduction and impact.

Review `docs/VALIDATION.md` for the exact completed checks and outstanding limits.
