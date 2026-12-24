"""Inspect wheel/sdist/source ZIP members and their checksums before distribution."""

import hashlib
import json
import tarfile
import zipfile
from pathlib import Path

from package_release import check_file

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_ASSETS = {
    "phone.html",
    "control.html",
    "viewer.html",
    "phone.js",
    "control.js",
    "viewer.js",
    "common.js",
    "style.css",
    "camera-controls.json",
}


def verify(path):
    """Inspect every included file, including standard build metadata.

    Args:
        path (Path): Built wheel, source ZIP or source tarball.
    Exception:
        ValueError: Unsafe paths, links, credential content or required assets are found missing.
    """
    files = {}
    if path.name.endswith((".whl", ".zip")):
        with zipfile.ZipFile(path) as archive:
            for member in archive.infolist():
                if member.is_dir():
                    continue
                if member.external_attr >> 16 & 0o170000 == 0o120000:
                    raise ValueError("Archive symlinks are not allowed.")
                data = archive.read(member)
                check_file(Path(member.filename), data)
                files[member.filename] = data
    else:
        with tarfile.open(path, "r:gz") as archive:
            for member in archive.getmembers():
                if member.isdir():
                    continue
                if not member.isfile():
                    raise ValueError("Non-regular archive entries are not allowed.")
                source = archive.extractfile(member)
                if source is None:
                    raise ValueError("Unreadable archive member.")
                data = source.read()
                check_file(Path(member.name), data)
                files[member.name] = data
    if path.name.endswith(".whl"):
        if not REQUIRED_ASSETS <= {
            name.removeprefix("mobocam/web/") for name in files if name.startswith("mobocam/web/")
        }:
            raise ValueError("Wheel is missing a required browser asset.")
    if path.name.endswith("-source.zip"):
        manifest_name = next(name for name in files if name.endswith("/RELEASE-MANIFEST.json"))
        prefix = manifest_name.removesuffix("RELEASE-MANIFEST.json")
        for name, digest in json.loads(files[manifest_name])["sha256"].items():
            if hashlib.sha256(files[prefix + name]).hexdigest() != digest:
                raise ValueError("Source file hash does not match the release manifest.")
    print(f"Verified {path.name}: {len(files)} files; no private runtime artifacts or literal access links.")


def main():
    """Verify every built distribution and the release checksum file."""
    verify_folder(ROOT / "dist")


def verify_folder(folder):
    """Verify a candidate directory before signing, publishing or consuming its artifacts.

    Args:
        folder (Path): Example: Path('dist'); artifact directory including SHA256SUMS.
    """
    artifacts = [path for path in folder.iterdir() if path.name.endswith((".whl", ".tar.gz", ".zip"))]
    if not artifacts:
        raise ValueError("No release artifacts were built.")
    for path in sorted(artifacts):
        verify(path)
    for line in (folder / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        expected, name = line.split("  ", 1)
        if Path(name).name != name or hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected:
            raise ValueError("Release checksum mismatch.")
    print("Release checksums match.")


if __name__ == "__main__":
    main()
