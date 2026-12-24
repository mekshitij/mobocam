"""Inspect a frozen application's architecture, assets and private-state exclusion."""

import argparse
import marshal
import re
from pathlib import Path, PureWindowsPath
from types import CodeType

import pefile
from package_release import check_file
from PyInstaller.archive.readers import CArchiveReader
from verify_artifacts import REQUIRED_ASSETS

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_FILES = {"access.json", "server.lock", "server.pem", "server-key.pem", "ca.cer"}


def verify_code(code):
    """Reject absolute build paths in application code filenames, recursively.

    Args:
        code (CodeType): Compiled application module or nested function.
    """
    assert not PureWindowsPath(code.co_filename).is_absolute(), "Private build filename in application code."
    for constant in code.co_consts:
        if isinstance(constant, CodeType):
            verify_code(constant)


def verify(executable, private_state=None):
    """Check the actual one-file archive, optionally against known private identities.

    Args:
        executable (Path): Frozen Windows executable to inspect without executing it.
        private_state (Path | None): Explicit local identity used only to detect accidental leakage.
    """
    with pefile.PE(str(executable)) as image:
        assert image.FILE_HEADER.Machine == 0x8664, "Expected an x64 Windows executable."
    archive = CArchiveReader(str(executable))
    names = {name.replace("\\", "/"): name for name in archive.toc}
    assert any(re.fullmatch(r"python3\d+\.dll", name) for name in names) and "PYZ.pyz" in names
    assert "mobocam/THIRD-PARTY-NOTICES.txt" in names
    for name in names:
        path = PureWindowsPath(name)
        assert not path.is_absolute() and ".." not in path.parts
        assert path.name not in PRIVATE_FILES
        assert not set(path.parts) & {".local", ".venv", "node_modules", "tests"}
    bundled_assets = {name.removeprefix("mobocam/web/") for name in names if name.startswith("mobocam/web/")}
    assert bundled_assets == REQUIRED_ASSETS, "Unexpected or missing browser assets."
    for asset in (ROOT / "src/mobocam/web").iterdir():
        if asset.is_file():
            name = "mobocam/web/" + asset.name
            check_file(Path(name), asset.read_bytes())
            assert name in names and archive.extract(names[name]) == asset.read_bytes(), (
                "Browser asset mismatch."
            )
    modules = archive.open_embedded_archive(names["PYZ.pyz"])
    application = [name for name in modules.toc if name == "mobocam" or name.startswith("mobocam.")]
    for name in application:
        verify_code(modules.extract(name))
    for name, entry in archive.toc.items():
        if entry[-1] == "s":
            verify_code(marshal.loads(archive.extract(name)))
    if private_state is not None:
        # Compare actual private values without logging, exporting or embedding them.
        import json

        secrets = [
            value.encode()
            for value in json.loads((private_state / "access.json").read_text()).values()
            if isinstance(value, str)
        ]
        secrets.append((private_state / "server-key.pem").read_bytes())
        assert all(len(value) >= 32 for value in secrets)
        payloads = [archive.extract(name) for name in archive.toc]
        payloads.extend(marshal.dumps(modules.extract(name)) for name in modules.toc)
        assert not any(secret in data for data in payloads if data for secret in secrets), (
            "Private identity leaked."
        )
    print(
        f"Verified {executable.name}: x64, bundled runtime, browser assets, {len(application)} app modules; "
        "no private state or absolute application code filenames."
    )


def main():
    """Inspect the artifact and optionally check an explicitly supplied private identity."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--private-state", type=Path)
    args = parser.parse_args()
    verify(args.executable, args.private_state)


if __name__ == "__main__":
    main()
