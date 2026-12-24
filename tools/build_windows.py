"""Build a self-contained Windows x64 EXE without collecting developer runtime state."""

import argparse
import hashlib
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
import tomllib
import zipfile
from importlib.metadata import distribution
from pathlib import Path

from package_release import check_file, source_files
from verify_artifacts import REQUIRED_ASSETS

ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "MoboCam"
BUILD_MARKER = ".mobocam-windows-build"
NOTICES_NAME = "THIRD-PARTY-NOTICES.txt"
METADATA_PACKAGES = ("qrcode", "filelock", "platformdirs")
BUILD_DEPENDENCIES = (
    "pyinstaller",
    "pyinstaller-hooks-contrib",
    "altgraph",
    "packaging",
    "pefile",
    "pywin32-ctypes",
    "setuptools",
)


def notices(root):
    """Preserve project, interpreter, packager and runtime distribution notices.

    Args:
        root (Path): Project root with MIT license and supplemental upstream notices.
    Returns:
        str: Human-readable combined license text without build-machine paths.
    Exception:
        ValueError: An expected interpreter or distribution license is absent.
    """
    sections = [
        "MoboCam bundled runtime and build-tool license notices\n\n"
        "Some build-tool components are included conservatively even if absent from the runtime.\n",
        "MoboCam — MIT\n" + (root / "LICENSE").read_text(encoding="utf-8"),
    ]
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if not python_license.is_file():
        raise ValueError("The Python interpreter license was not found.")
    sections.append(
        "CPython " + platform.python_version() + "\n" + python_license.read_text(encoding="utf-8")
    )
    runtime = [
        line.split("==", 1)[0]
        for line in (root / "requirements.lock").read_text().splitlines()
        if line and not line.startswith("#")
    ]
    for name in sorted(set(runtime) | set(BUILD_DEPENDENCIES)):
        package = distribution(name)
        licenses = [
            file
            for file in package.files or []
            if ".dist-info" in str(file)
            and file.name.casefold().startswith(("license", "copying", "notice", "authors"))
        ]
        if not licenses:
            raise ValueError(f"No license notice found for {name}; review before redistribution.")
        for file in sorted(licenses):
            text = package.locate_file(file).read_text(encoding="utf-8", errors="replace")
            sections.append(f"{package.metadata['Name']} {package.version} — {file.name}\n" + text)
    for path in sorted((root / "packaging/licenses").glob("*.txt")):
        sections.append(path.name + "\n" + path.read_text(encoding="utf-8"))
    return ("\n\n" + "=" * 78 + "\n\n").join(sections)


def version_resource(version):
    """Create native Windows file metadata with no machine-specific identifiers.

    Args:
        version (str): Example: '0.1.1'; project release version.
    Returns:
        str: PyInstaller's native version-resource representation.
    """
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    numbers = (*map(int, version.split(".")), 0)
    values = {
        "CompanyName": "MoboCam contributors",
        "FileDescription": "MoboCam local camera studio",
        "FileVersion": version,
        "InternalName": APP_NAME,
        "OriginalFilename": APP_NAME + ".exe",
        "ProductName": APP_NAME,
        "ProductVersion": version,
        "LegalCopyright": "Copyright 2026 MoboCam contributors — MIT licensed",
    }
    return str(
        VSVersionInfo(
            ffi=FixedFileInfo(
                filevers=numbers,
                prodvers=numbers,
                mask=0x3F,
                flags=0x2,
                OS=0x40004,
                fileType=0x1,
                subtype=0,
                date=(0, 0),
            ),
            kids=[
                StringFileInfo(
                    [StringTable("040904B0", [StringStruct(key, value) for key, value in values.items()])]
                ),
                VarFileInfo([VarStruct("Translation", [1033, 1200])]),
            ],
        )
    )


def build(root, work, destination):
    """Freeze only the installed app and reviewed assets, then prepare a portable ZIP.

    Args:
        root (Path): Source project root.
        work (Path): Explicit, owned build workspace; never a source or output ancestor.
        destination (Path): Release output directory.
    Returns:
        Path: Completed standalone executable.
    Exception:
        ValueError: Platform, interpreter, version or build-directory ownership is invalid.
        subprocess.CalledProcessError: The packager fails.
    """
    if (
        sys.platform != "win32"
        or struct.calcsize("P") != 8
        or platform.machine().upper() not in {"AMD64", "X86_64"}
    ):
        raise ValueError("Build this artifact with a Windows x64 Python interpreter.")
    from mobocam import __version__
    from mobocam.config import WEB

    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if version != __version__:
        raise ValueError("Install this project version in the build environment first.")
    source_files(root)
    installed_assets = {path.name for path in WEB.iterdir() if path.is_file()}
    if installed_assets != REQUIRED_ASSETS or any(path.is_dir() for path in WEB.iterdir()):
        raise ValueError("Installed browser assets do not match the reviewed public asset list.")
    for path in WEB.iterdir():
        check_file(Path("src/mobocam/web") / path.name, path.read_bytes())
    work = work.resolve()
    if (
        work == root.resolve()
        or root.resolve().is_relative_to(work)
        or destination.resolve().is_relative_to(work)
    ):
        raise ValueError("The build workspace cannot contain the source or release output.")
    marker = work / BUILD_MARKER
    if work.exists() and any(work.iterdir()) and not marker.is_file():
        raise ValueError("Refusing to reuse a non-empty build directory without a MoboCam ownership marker.")
    work.mkdir(parents=True, exist_ok=True)
    marker.touch()
    destination.mkdir(parents=True, exist_ok=True)
    license_path = work / NOTICES_NAME
    license_path.write_text(notices(root), encoding="utf-8")
    version_path = work / "windows-version.txt"
    version_path.write_text(version_resource(version), encoding="utf-8")
    arguments = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--console",
        "--noupx",
        "--clean",
        "--noconfirm",
        "--name",
        APP_NAME,
        "--distpath",
        str(work / "frozen"),
        "--workpath",
        str(work / "analysis"),
        "--specpath",
        str(work / "spec"),
        "--version-file",
        str(version_path),
        "--collect-data",
        "mobocam",
        "--collect-submodules",
        "filelock",
        "--exclude-module",
        "tkinter",
        "--add-data",
        str(license_path) + os.pathsep + "mobocam",
    ]
    for name in METADATA_PACKAGES:
        arguments.extend(["--copy-metadata", name])
    arguments.append(str(root / "packaging/windows_entry.py"))
    environment = os.environ.copy()
    environment["PYINSTALLER_CONFIG_DIR"] = str(work / "cache")
    subprocess.run(arguments, env=environment, check=True)
    executable = destination / f"MoboCam-{version}-windows-x64.exe"
    shutil.copyfile(work / "frozen/MoboCam.exe", executable)
    manifest = {
        "version": version,
        "architecture": "windows-x64",
        "authenticode": "unsigned",
        "python": platform.python_version(),
        "pyinstaller": distribution("pyinstaller").version,
        "executable": executable.name,
        "sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
        "runtimeDependencies": {name: distribution(name).version for name in sorted(runtime_names(root))},
    }
    bundle = bundle_windows(root, executable, license_path.read_bytes(), manifest)
    print(f"Built {executable.name} ({executable.stat().st_size / 1024 / 1024:.1f} MiB) and {bundle.name}")
    return executable


def bundle_windows(root, executable, license_data, manifest):
    """Recreate a portable bundle and metadata from the exact final EXE bytes.

    Args:
        root (Path): Source root containing LICENSE and packaging instructions.
        executable (Path): Example: Path('dist/MoboCam-0.1.2-windows-x64.exe'); final binary.
        license_data (bytes): Full combined third-party license notices.
        manifest (dict): Build metadata and verified Windows signature status.
    Returns:
        Path: Rebuilt portable ZIP containing the identical executable.
    """
    metadata = dict(manifest, sha256=hashlib.sha256(executable.read_bytes()).hexdigest())
    manifest_data = (json.dumps(metadata, indent=2) + "\n").encode("utf-8")
    executable.with_suffix(".json").write_bytes(manifest_data)
    bundle = executable.with_suffix(".zip")
    with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(executable, "MoboCam/MoboCam.exe")
        archive.write(root / "LICENSE", "MoboCam/LICENSE")
        archive.write(root / "packaging/WINDOWS-START-HERE.txt", "MoboCam/START-HERE.txt")
        archive.writestr("MoboCam/" + NOTICES_NAME, license_data)
        archive.writestr("MoboCam/RELEASE.json", manifest_data)
    return bundle


def runtime_names(root):
    """Read names from the reviewed runtime pin file.

    Args:
        root (Path): Source project root.
    Returns:
        list[str]: Pinned runtime distribution names.
    """
    return [
        line.split("==", 1)[0]
        for line in (root / "requirements.lock").read_text().splitlines()
        if line and not line.startswith("#")
    ]


def main():
    """Build the Windows release with an optional explicit intermediate directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, default=ROOT / "build/windows")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    build(ROOT, args.work_dir, args.output_dir)


if __name__ == "__main__":
    main()
