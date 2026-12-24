# Preparing a public release

Publish only the allowlisted source package and reviewed release assets.
Do not upload a development workspace or any runtime data directory.

1. Run Python tests/lint, JavaScript syntax checks and browser tests as documented
   in CONTRIBUTING.md. Record device/browser limitations in VALIDATION.md.
2. Audit current runtime pins with `python -m pip_audit -r requirements.lock
   --no-deps --disable-pip` and run `npm audit`. Resolve confirmed dependency
   issues or explicitly document remaining release blockers.
3. If updating dependencies, install them in the test environment, repeat relevant
   checks, then run `python tools/export_lock.py` to capture runtime-only versions.
4. Run `python -m build` to create the wheel and source distribution, then
   `python tools/package_release.py` for the allowlisted source ZIP and SHA256SUMS.
   Run `python tools/verify_artifacts.py` and inspect every archive; private state, keys, access links and device data must
   be absent. Never ZIP the running app directory with an unrestricted file glob.
5. Test installation from the wheel in a new environment and open the dashboard.
   Confirm that package data includes all browser assets.
6. Before a stable release, complete the physical Android/iPhone/OBS/USB checklist in
   VALIDATION.md. A release candidate may be shared with these limitations
   explicit; synthetic hardware controls are not physical phone verification.
7. Create the public repository, enable private security reporting, and review its
   final files and dependency licenses. Push/tag/upload only after the project
   owner approves the exact public content. Pull-request CI prepares artifacts;
   publishing uses the separate protected release workflow in GITHUB_SETUP.md.

## GitHub release pipeline

Follow GITHUB_SETUP.md once to configure main-branch protection and the release
environment. Every contributor can propose a pull request; maintainers control
merges and releases. The Publish MoboCam workflow runs only from main, reruns the
CI workflow, and consumes that run's verified candidate artifacts.

Select unsigned explicitly until a signing provider has approved the project.
For SignPath, complete CODE_SIGNING.md and configure its scoped submitter token
and public environment variables. Signing and publisher/timestamp verification
must succeed; failure does not fall back to an unsigned signed-labeled release.

The workflow recreates the portable ZIP, JSON manifest and checksums after
signing, then inspects and smoke-tests the final binary. A separate publishing
job creates the GitHub Release with a short-lived contents:write token. It does
not execute repository scripts. Draft/prerelease is the default; maintainers can
inspect the result before publishing. Never overwrite an existing version tag.
This workflow does not publish to PyPI or install updates on users' computers.

The source ZIP contains RELEASE-MANIFEST.json with per-file SHA-256 hashes. Its
builder rejects private file types and literal bearer URLs in included source.
These checks supplement review; they are not a guarantee of secret detection.
The wheel includes only the MoboCam Python package, bundled web assets and license.

The included GitHub Actions workflow pins official actions by full commit SHA and
uses read-only repository permissions. Its OS/Python matrix must actually run
after publication; preparing that workflow locally does not establish CI success.
