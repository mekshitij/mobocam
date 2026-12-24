# Code signing policy

## Current policy

MoboCam supports a SignPath-backed Windows release workflow. Service enrollment,
provider approval and a valid signature are separate from adding this workflow.
Local builds are unsigned. Every release must identify its actual signing status
in the release notes and Windows JSON manifest. Verify the EXE signature with
Windows, not only the text of its manifest.

For signed releases, the workflow requires a valid embedded Authenticode signature
from the configured publisher and a trusted timestamp. It verifies the final EXE,
then regenerates the portable ZIP and SHA-256 hashes. Missing configuration or
an invalid signature fails the release without an unsigned fallback.

The phone's locally generated HTTPS CA is unrelated to Windows publisher signing.
It enables browser camera access on a private installation. It must not be used
as a public Windows signing certificate or included in a downloadable release.
Self-signed publisher certificates are useful for controlled testing, but do not
provide normal public Windows publisher trust. Signing also does not guarantee
that SmartScreen reputation warnings disappear.

## Recommended open-source service

SignPath Foundation offers free signing for qualifying open-source projects,
subject to approval and ongoing conditions. Its signing keys are held in an HSM.
The project needs a public maintained repository, released binaries, clear
documentation, MFA, defined review/signing roles and human release approval.
A new project is not automatically eligible; establish a public project and
unsigned prerelease while applying. See the provider's current terms.

After acceptance, publish the provider-required attribution:

> Free code signing provided by SignPath.io, certificate by SignPath Foundation

That attribution describes approved SignPath-signed releases only; this source
file does not assert that an account or certificate has been approved.

If unavailable, a maintainer can evaluate Azure Artifact Signing where eligible
or a CA-backed signing service. This repository's implemented signing integration
is SignPath. Other providers require a reviewed workflow change and the same
final signature/ZIP/checksum verification.

## Maintainer roles

- Authors and reviewers: trusted project maintainers with GitHub write access;
  external contributors submit reviewed pull requests.
- Release approvers: trusted reviewers assigned to the GitHub release environment.
- Signing approvers: people assigned to approve the project's production requests
  in SignPath. The submitter token alone must not authorize production signing.

Before enrollment, list the actual public team/user references for these roles
in this policy as required by the provider. Keep personal credentials and private
contact details out of the repository. Review workflow changes as carefully as
application code, and protect the main branch and release environment.

## Privacy and removal

MoboCam transfers camera/audio, signaling and controls only as requested by the
operator to the chosen local peers. It has no app analytics or hosted media relay.
The operator explicitly installs a local phone CA and grants capture permission.
Runtime identities, local CA/server certificates, private keys and real device
session data are excluded from source and release packages.

Release CI sends public build artifacts and GitHub provenance to the signing
provider when a maintainer requests signing. This is separate from running the
camera application and does not upload camera sessions. The provider's privacy
terms apply to signing-service operations.

To remove MoboCam, stop it, delete the EXE/extracted application directory and
remove its installed local CA from the phone. Optionally delete the stopped app's
per-user MoboCam data directory to revoke its saved identity; this invalidates
old pairing links. For source installations, remove the project's private virtual
environment as well. The app does not install system camera drivers or an
automatic updater. New versions are downloaded from the project's releases.

See [GitHub setup](GITHUB_SETUP.md) for the protected environment, service variables
and maintainer release steps.

References: [SignPath Foundation](https://signpath.org/),
[conditions](https://signpath.org/terms.html),
[Windows signing options](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options).
