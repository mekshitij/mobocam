"""Create a reproducible source ZIP from an allowlist, rejecting private artifacts."""

import hashlib
import json
import re
import tomllib
import zipfile
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = (
    "pyproject.toml",
    "MANIFEST.in",
    "LICENSE",
    "README.md",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "CHANGELOG.md",
    ".gitignore",
    "package.json",
    "package-lock.json",
    "playwright.config.js",
    "eslint.config.js",
    "requirements.lock",
    "requirements-windows-build.lock",
    "Start-MoboCam.cmd",
    "Start-MoboCam-USB.cmd",
    "Open-MoboCam.cmd",
    "Start-MoboCam.ps1",
)
SOURCE_DIRS = ("src/mobocam", "tests", "tools", "docs", ".github", "packaging")
EXTENSIONS = {".py", ".js", ".cjs", ".json", ".html", ".css", ".md", ".yml", ".txt", ".ps1", ".xml"}
SKIP_PARTS = {
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
    ".local",
    ".venv",
    "test-results",
    "playwright-report",
    "htmlcov",
    "work",
    "outputs",
}
PRIVATE_NAMES = {"access.json", "server.lock", "server.pem", "server-key.pem", "ca.cer", ".env"}
PRIVATE_EXTENSIONS = {
    ".pem",
    ".key",
    ".cer",
    ".crt",
    ".der",
    ".pfx",
    ".p12",
    ".log",
    ".png",
    ".jpg",
    ".jpeg",
    ".heic",
    ".mp4",
    ".mov",
    ".wav",
    ".mp3",
    ".har",
    ".pcap",
    ".pcapng",
    ".sqlite",
    ".db",
    ".dmp",
    ".pyc",
    ".pyo",
}
BEARER_URL = re.compile(rb"https?://[^\s\"'<>]+#[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])")
PRIVATE_KEY = re.compile(rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----")
PROFILE_PATH = re.compile(rb"(?i)(?:[a-z]:[\\/]+users[\\/]+|/(?:users|home)/)[^\\/\s\"'<>]+")
ACCESS_DUMP = re.compile(rb'"(?:send|view|control)"\s*:\s*"[A-Za-z0-9_-]{43}"')
SERVICE_TOKEN = re.compile(
    rb"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|AKIA[A-Z0-9]{16})\b"
)
ZIP_DATE = (1980, 1, 1, 0, 0, 0)


def check_file(relative, data):
    """Reject runtime identities and literal bearer URLs before building an archive.

    Args:
        relative (Path): Example: Path('src/mobocam/server.py'); archive-relative name.
        data (bytes): Complete candidate file content.
    Exception:
        ValueError: The file contains private runtime material or a disallowed path.
    """
    portable = PureWindowsPath(str(relative))
    parts = {part.casefold() for part in portable.parts}
    if (
        relative.is_absolute()
        or portable.is_absolute()
        or portable.drive
        or ".." in portable.parts
        or parts & SKIP_PARTS
        or portable.name.casefold() in PRIVATE_NAMES
        or portable.name.casefold().startswith(".env.")
        or portable.suffix.casefold() in PRIVATE_EXTENSIONS
    ):
        raise ValueError(f"Private or unsafe artifact rejected: {relative}")
    if any(pattern.search(data) for pattern in (PRIVATE_KEY, BEARER_URL, ACCESS_DUMP, SERVICE_TOKEN)):
        raise ValueError(f"Potential private credential content rejected: {relative}")
    if portable.suffix.casefold() != ".exe" and PROFILE_PATH.search(data):
        raise ValueError(f"Private user-profile path rejected: {relative}")


def source_files(root):
    """Collect only reviewed source locations; ignored files are not a packaging policy.

    Args:
        root (Path): Example: Path('.'); project root.
    Returns:
        dict[str, bytes]: Safe relative file names and contents.
    Exception:
        ValueError: A symlink, escape or sensitive file is found in an allowed location.
    """
    root = root.resolve()
    candidates = [root / name for name in ROOT_FILES if (root / name).is_file()]
    for name in SOURCE_DIRS:
        candidates.extend(
            path
            for path in (root / name).rglob("*")
            if path.is_file()
            and path.suffix.lower() in EXTENSIONS
            and not set(path.relative_to(root).parts) & SKIP_PARTS
        )
    files = {}
    for path in sorted(candidates):
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError("Source symlinks and paths outside the project are not packaged.")
        relative = path.relative_to(root)
        data = path.read_bytes()
        check_file(relative, data)
        files[relative.as_posix()] = data
    return files


def build_source(root, destination):
    """Write a deterministic source archive and per-file SHA-256 manifest.

    Args:
        root (Path): Project root with pyproject.toml metadata.
        destination (Path): Output directory, for example Path('dist').
    Returns:
        Path: Completed source ZIP.
    Exception:
        ValueError: Project metadata or included artifacts are unsafe.
    """
    metadata = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = metadata["version"]
    if metadata["name"] != "mobocam" or not re.fullmatch(r"\d+\.\d+\.\d+[A-Za-z0-9.-]*", version):
        raise ValueError("Unexpected release metadata.")
    files = source_files(root)
    files["RELEASE-MANIFEST.json"] = (
        json.dumps(
            {
                "version": version,
                "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())},
            },
            indent=2,
        )
        + "\n"
    ).encode()
    destination.mkdir(parents=True, exist_ok=True)
    archive_path = destination / f"mobocam-{version}-source.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(f"mobocam-{version}/{name}", date_time=ZIP_DATE)
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return archive_path


def main():
    """Build the public source ZIP and checksums without accessing private state."""
    destination = ROOT / "dist"
    archive = build_source(ROOT, destination)
    write_checksums(destination)
    print(f"Created {archive.name}; {len(source_files(ROOT))} source files passed the archive checks.")


def write_checksums(destination):
    """Hash the final downloadable bytes after packaging or code signing.

    Args:
        destination (Path): Example: Path('dist'); reviewed artifact directory.
    """
    artifacts = sorted(
        path
        for path in destination.iterdir()
        if path.name.endswith((".whl", ".tar.gz", ".zip", "-windows-x64.exe", "-windows-x64.json"))
    )
    checksums = "".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in artifacts
    )
    (destination / "SHA256SUMS").write_text(checksums, encoding="ascii")


if __name__ == "__main__":
    main()
