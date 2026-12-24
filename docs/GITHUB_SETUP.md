# GitHub setup for contributions and releases

## Upload the source

Extract the reviewed source ZIP and upload its contents to the repository's
`main` branch. Keep README.md, pyproject.toml, src and .github at the repository
root. The .github directory contains the workflows and must be included.
Keep compiled downloads in GitHub Releases; runtime state stays outside Git.

## Contributors

Anyone can fork the repository, create a branch and open a pull request.
Contributors do not need repository write access, signing access or secrets.
The MoboCam checks workflow runs Python tests on Windows/macOS/Linux, Chromium
browser workflows including Android emulation, dependency checks, source privacy
checks and a Windows executable build/smoke test. New fork contributors may need
a maintainer to approve their first Actions run under GitHub's fork policy.

A maintainer reviews changes and merges accepted pull requests. Changes to
workflows, package lists, signing policy and release scripts need particular
attention. No contribution is automatically merged or released.

## One-time repository settings

1. Under Settings > Actions > General, keep default workflow token permissions
   read-only. Do not enable write tokens or secret access for fork pull requests.
2. Under Settings > Rules > Rulesets, protect `main`: require pull requests,
   conversation resolution and the `all-checks` status from MoboCam checks.
   Select the actual emitted status after the first CI run. Block force pushes
   and deletion. Require a trusted review when the team has enough reviewers;
   do not configure an approval policy that a one-person team cannot satisfy.
3. Assign trusted maintainers to review workflow/release changes, preferably using
   a CODEOWNERS file with the team's actual GitHub users or groups.
4. Under Settings > Environments, create an environment named **release**.
   Set deployment branches to selected branches/tags, with exactly one branch
   rule named `main` and no tag rule. Configure required trusted reviewers.
   The release preflight checks these settings and stops if they are missing.
   YAML alone does not configure them. If preventing self-review, a second
   maintainer must be available to approve a run started by the first maintainer.
5. Enable private vulnerability reporting and secret scanning/push protection
   where available. Require MFA for maintainers. Review Dependabot pull requests;
   updates are proposed, not automatically trusted or merged.

Do not share passwords, tokens, private certificates or signing keys in issues,
pull requests or chat. A signed EXE uses a public publisher identity; the runtime
phone CA is a separate identity created privately on each installation.

## Signing setup

Apply to SignPath Foundation using the process in CODE_SIGNING.md. Until accepted,
use an explicitly unsigned prerelease. Acceptance is not guaranteed for a new
project; reputation, existing releases and policy compliance are considered.

After the project is approved, install the SignPath GitHub App for this repository,
link its trusted GitHub build integration and configure a production signing
policy with human approval. Import packaging/signpath-artifact.xml. The workflow
uploads one file named MoboCam.exe inside a GitHub artifact ZIP, and supplies its
numeric version for product/file metadata restrictions. Configure trusted
timestamping in the signing policy and verify the first real request with SignPath.
Use GitHub-hosted runners, the `main` branch and this repository/workflow as the
allowed origin; include the reusable CI workflow in the provider's policy review.

In the **release environment**, add these values from your approved service:

| Type | Name | Value |
| --- | --- | --- |
| Secret | SIGNPATH_API_TOKEN | Submitter token scoped to the project/policy |
| Variable | SIGNPATH_ORGANIZATION_ID | SignPath organization ID |
| Variable | SIGNPATH_PROJECT_SLUG | Project slug |
| Variable | SIGNPATH_SIGNING_POLICY_SLUG | Approved production signing policy |
| Variable | SIGNPATH_ARTIFACT_CONFIGURATION_SLUG | Imported EXE artifact configuration |
| Variable | WINDOWS_SIGNER_SUBJECT | Exact expected production signer certificate subject |

Get the expected subject from the approved provider/certificate through a trusted
channel. It is public configuration, not the token and not the local phone CA.
Never upload a PFX/private key to the repository. The signing key stays with the
provider; the workflow receives only a scoped signing-request token.

## Make a release

1. Merge reviewed changes and update pyproject.toml and src/mobocam/__init__.py
   together to a new numeric X.Y.Z version. Keep dependency lock files current.
   The workflow derives the tag and EXE filename from pyproject.toml.
2. Go to Actions > **Publish MoboCam** > Run workflow, selecting `main`.
3. Choose `unsigned` before service approval, or `signpath` after configuration.
   Leave prerelease enabled until physical-device/OBS validation is complete.
   Leave **publish immediately** disabled to create a draft for final inspection.
4. The workflow reruns all checks, then waits for the release environment approval.
   In signed mode, also approve the signing request in SignPath within its timeout.
5. Review the draft release, signature status, JSON manifest, portable ZIP and
   SHA256SUMS, then publish it through GitHub. The immediate-publish option is
   available to maintainers who deliberately select it before running the workflow.

The release workflow never signs fork pull requests. Signing failures stop the
release; they do not silently produce an unsigned download labeled signed.
Signed output is verified on Windows against the configured publisher and a
timestamp, then its ZIP and hashes are recreated. The final EXE is inspected and
smoke-tested again. Only a separate job that executes no checked-out source gets
contents:write permission to create the release. No personal access token is
needed for publishing; GitHub's short-lived workflow token is used.

The workflow atomically creates a new tag at the checked commit before creating
the release; an existing version tag causes a failure and is never overwritten.
For a failed partial run, inspect any tag or draft that was created before retrying;
do not replace already published bytes
under an existing release version. Create a new version for changed downloads.

References: [GitHub environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments),
[GitHub secure workflow guidance](https://docs.github.com/en/actions/reference/security/secure-use),
[SignPath GitHub integration](https://docs.signpath.io/trusted-build-systems/github).
