"""Version-aware release preparation; signing fails closed and publishing stays in GitHub Actions."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

from build_windows import NOTICES_NAME, bundle_windows
from package_release import write_checksums
from verify_artifacts import verify_folder

ROOT = Path(__file__).resolve().parents[1]
VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+")
SIGNING_VARIABLES = (
    "SIGNPATH_API_TOKEN",
    "SIGNPATH_ORGANIZATION_ID",
    "SIGNPATH_PROJECT_SLUG",
    "SIGNPATH_SIGNING_POLICY_SLUG",
    "SIGNPATH_ARTIFACT_CONFIGURATION_SLUG",
    "WINDOWS_SIGNER_SUBJECT",
)
SIGNING_NAME = "MoboCam.exe"


def metadata(root):
    """Read a safe version from the project's authoritative metadata.

    Args:
        root (Path): Source root containing pyproject.toml.
    Returns:
        dict[str, str]: Canonical version, tag and executable filename.
    Exception:
        ValueError: Version is not a simple numeric X.Y.Z release.
    """
    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
        raise ValueError("Release versions must use numeric X.Y.Z format.")
    return {"version": version, "tag": "v" + version, "windows-exe": f"MoboCam-{version}-windows-x64.exe"}


def stage_signing(root, destination):
    """Copy only the reviewed unsigned EXE into the signing service input directory.

    Args:
        root (Path): Source root with verified dist artifacts.
        destination (Path): Example: Path('work/signing-input'); new or empty directory.
    Exception:
        ValueError: Destination is not empty or candidate metadata is inconsistent.
    """
    verify_folder(root / "dist")
    validate_assets(root)
    executable = root / "dist" / metadata(root)["windows-exe"]
    manifest = json.loads(executable.with_suffix(".json").read_text(encoding="utf-8"))
    if (
        manifest.get("executable") != executable.name
        or manifest.get("authenticode") != "unsigned"
        or manifest.get("sha256") != hashlib.sha256(executable.read_bytes()).hexdigest()
    ):
        raise ValueError("Signing input must match the reviewed unsigned manifest.")
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Signing input directory must be empty.")
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(executable, destination / SIGNING_NAME)


def validate_signing(environment):
    """Require the provider configuration without printing credential values.

    Args:
        environment (Mapping[str, str]): CI environment with the submitter token and public configuration.
    Exception:
        ValueError: Any required signing variable is missing or empty.
    """
    missing = [name for name in SIGNING_VARIABLES if not environment.get(name, "").strip()]
    if missing:
        raise ValueError("Missing signing configuration: " + ", ".join(missing))


def validate_assets(root):
    """Require exactly one version's expected downloads and complete checksum coverage.

    Args:
        root (Path): Source root containing the candidate dist directory.
    Exception:
        ValueError: Stale, missing, extra or unhashed files are present.
    """
    version = metadata(root)["version"]
    prefix = f"MoboCam-{version}-windows-x64"
    expected = {prefix + suffix for suffix in (".exe", ".zip", ".json")}
    expected.update(
        {f"mobocam-{version}-source.zip", f"mobocam-{version}.tar.gz", f"mobocam-{version}-py3-none-any.whl"}
    )
    folder = root / "dist"
    if {path.name for path in folder.iterdir()} != expected | {"SHA256SUMS"}:
        raise ValueError("The release directory must contain exactly this version's expected downloads.")
    covered = [(line.split("  ", 1))[1] for line in (folder / "SHA256SUMS").read_text().splitlines()]
    if set(covered) != expected or len(covered) != len(expected):
        raise ValueError("Every release asset must have exactly one checksum.")


def signature(executable, subject=None):
    """Ask Windows to validate the final signature, or explicitly require unsigned status.

    Args:
        executable (Path): Final release executable.
        subject (str | None): Exact configured public publisher subject; None means unsigned mode.
    Returns:
        dict: Verified Windows status, publisher subject and timestamp presence.
    Exception:
        ValueError: The platform, publisher, signature or timestamp does not match.
        subprocess.CalledProcessError: Windows rejects the executable signature.
    """
    if sys.platform != "win32":
        raise ValueError("Verify release signatures on Windows.")
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if not shell:
        raise ValueError("Windows PowerShell is required for signature verification.")
    arguments = [
        shell,
        "-NoLogo",
        "-NoProfile",
        "-File",
        str(ROOT / "tools/verify_signature.ps1"),
        "-Path",
        str(executable),
    ]
    arguments.extend(["-ExpectedSubject", subject] if subject else ["-Unsigned"])
    result = subprocess.run(arguments, check=True, capture_output=True, text=True, encoding="utf-8")
    status = json.loads(result.stdout.lstrip("\ufeff"))
    expected = "Valid" if subject else "NotSigned"
    if status.get("status") != expected or (
        subject and (status.get("subject") != subject or status.get("timestamped") is not True)
    ):
        raise ValueError("Windows signature verification did not match release policy.")
    return status


def finalize(root, mode, signed_path=None, subject=None):
    """Repackage verified final bytes and regenerate checksums after optional signing.

    Args:
        root (Path): Source root with candidate dist artifacts.
        mode (str): Example: 'signpath'; either 'signpath' or 'unsigned'.
        signed_path (Path | None): SignPath output EXE when signed mode was requested.
        subject (str | None): Exact approved publisher subject for signed mode.
    Exception:
        ValueError: Mode, file, publisher or existing artifact identities are inconsistent.
    """
    if mode not in {"unsigned", "signpath"}:
        raise ValueError("Unknown signing mode.")
    if mode == "signpath" and (not subject or not subject.strip() or signed_path is None):
        raise ValueError("Signed releases require a signed file and expected publisher.")
    info = metadata(root)
    folder = root / "dist"
    executable = folder / info["windows-exe"]
    verify_folder(folder)
    validate_assets(root)
    manifest = json.loads(executable.with_suffix(".json").read_text(encoding="utf-8"))
    if manifest.get("version") != info["version"] or manifest.get("executable") != executable.name:
        raise ValueError("The Windows manifest does not match the release version.")
    with zipfile.ZipFile(executable.with_suffix(".zip")) as archive:
        license_data = archive.read("MoboCam/" + NOTICES_NAME)
    final_path = signed_path if mode == "signpath" else executable
    status = signature(final_path, subject if mode == "signpath" else None)
    if mode == "signpath":
        shutil.copyfile(signed_path, executable)
    manifest["authenticode"] = "verified" if mode == "signpath" else "unsigned"
    manifest["windowsSignature"] = status
    bundle_windows(root, executable, license_data, manifest)
    write_checksums(folder)
    verify_folder(folder)
    print("Final release bytes verified; Windows mode: " + mode)


def notes(root, mode, destination):
    """Write release notes identifying signing status and remaining device limits.

    Args:
        root (Path): Source root with project metadata.
        mode (str): Explicit 'unsigned' or 'signpath' workflow choice.
        destination (Path): Example: Path('work/release-notes.md'); release body path.
    """
    info = metadata(root)
    status = (
        "Windows EXE: verified Authenticode signature and timestamp."
        if mode == "signpath"
        else "Windows EXE: unsigned. Windows may display an unknown-publisher or reputation warning."
    )
    body = (
        f"# MoboCam {info['tag']}\n\nAndroid/iPhone browser camera streaming to OBS with local PC controls.\n\n"
        + status
        + "\n\nUse the Windows EXE or portable ZIP; Python is bundled. "
        "Install and verify the phone's local HTTPS certificate using the PC dashboard.\n\n"
        "Check SHA256SUMS and the Windows JSON manifest for these exact assets. "
        "Signing does not guarantee that SmartScreen will show no warning.\n\n"
        "Device support and sustained 4K depend on the phone/browser/network. "
        "See docs/PHONES.md, docs/VALIDATION.md and docs/CODE_SIGNING.md. "
        "Code signing policy: see docs/CODE_SIGNING.md.\n"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(body, encoding="utf-8")


def main():
    """Prepare CI metadata, signing inputs or verified final release assets."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["metadata", "validate-signing", "stage", "finalize", "notes"])
    parser.add_argument("--github-output", action="store_true")
    parser.add_argument("--mode", choices=["unsigned", "signpath"], default="unsigned")
    parser.add_argument("--path", type=Path)
    args = parser.parse_args()
    if args.command == "metadata":
        info = metadata(ROOT)
        if args.github_output:
            with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
                output.write("".join(f"{key}={value}\n" for key, value in info.items()))
        print(json.dumps(info))
    elif args.command == "validate-signing":
        validate_signing(os.environ)
    elif args.command == "stage":
        stage_signing(ROOT, args.path or ROOT / "work/signing-input")
    elif args.command == "finalize":
        finalize(ROOT, args.mode, args.path, os.environ.get("WINDOWS_SIGNER_SUBJECT"))
    elif args.command == "notes":
        notes(ROOT, args.mode, args.path or ROOT / "work/release-notes.md")


if __name__ == "__main__":
    main()
