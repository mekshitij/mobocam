"""Protect signing failure behavior and final-byte packaging consistency."""

import hashlib
import importlib
import json
import zipfile
from pathlib import Path
from unittest.mock import Mock

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"


@pytest.fixture
def release(monkeypatch):
    """Load maintainer release helpers using their normal command-line import path.

    Args:
        monkeypatch (MonkeyPatch): Test-local import and environment isolation.
    Returns:
        ModuleType: Loaded release helpers.
    """
    monkeypatch.syspath_prepend(str(TOOLS))
    return importlib.import_module("release")


def test_signed_mode_cannot_fall_back_to_unsigned(release, tmp_path):
    """Missing signing configuration stops before any artifact can be labeled signed."""
    with pytest.raises(ValueError, match="signed file and expected publisher"):
        release.finalize(tmp_path, "signpath")
    with pytest.raises(ValueError, match="Missing signing configuration") as error:
        release.validate_signing({"SIGNPATH_API_TOKEN": "test-secret-not-for-output"})
    assert "test-secret-not-for-output" not in str(error.value)


def test_release_metadata_rejects_shell_and_tag_payloads(release, tmp_path):
    """A malformed version cannot reach a filename, workflow output or release tag."""
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.1.2; invalid"', encoding="utf-8")
    with pytest.raises(ValueError, match="numeric"):
        release.metadata(tmp_path)


def test_final_bundle_and_checksums_use_verified_signed_bytes(release, tmp_path, monkeypatch):
    """Signing changes the download bytes; every published representation must follow them."""
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.1.2"', encoding="utf-8")
    (tmp_path / "LICENSE").write_text("MIT license example", encoding="utf-8")
    (tmp_path / "packaging").mkdir()
    (tmp_path / "packaging/WINDOWS-START-HERE.txt").write_text("Read RELEASE.json", encoding="utf-8")
    folder = tmp_path / "dist"
    folder.mkdir()
    executable = folder / "MoboCam-0.1.2-windows-x64.exe"
    executable.write_bytes(b"unsigned synthetic test bytes")
    manifest = {"version": "0.1.2", "executable": executable.name, "authenticode": "unsigned"}
    executable.with_suffix(".json").write_text(json.dumps(manifest), encoding="utf-8")
    with zipfile.ZipFile(executable.with_suffix(".zip"), "w") as archive:
        archive.writestr("MoboCam/THIRD-PARTY-NOTICES.txt", "synthetic license fixture")
    signed = tmp_path / "signed.exe"
    signed.write_bytes(b"verified signed synthetic test bytes")
    subject = "CN=Example Open Source Publisher"
    verifier = Mock(return_value={"status": "Valid", "subject": subject, "timestamped": True})
    monkeypatch.setattr(release, "signature", verifier)
    monkeypatch.setattr(release, "verify_folder", Mock())
    monkeypatch.setattr(release, "validate_assets", Mock())
    release.finalize(tmp_path, "signpath", signed, subject)
    verifier.assert_called_once_with(signed, subject)
    metadata = json.loads(executable.with_suffix(".json").read_text(encoding="utf-8"))
    assert metadata["authenticode"] == "verified"
    assert metadata["sha256"] == hashlib.sha256(signed.read_bytes()).hexdigest()
    with zipfile.ZipFile(executable.with_suffix(".zip")) as archive:
        assert archive.read("MoboCam/MoboCam.exe") == signed.read_bytes()
        assert json.loads(archive.read("MoboCam/RELEASE.json")) == metadata
    checksums = (folder / "SHA256SUMS").read_text(encoding="ascii")
    assert f"{metadata['sha256']}  {executable.name}\n" in checksums


def test_invalid_signed_file_cannot_replace_candidate(release, tmp_path, monkeypatch):
    """A provider failure preserves the original download instead of silently publishing it."""
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.1.2"', encoding="utf-8")
    folder = tmp_path / "dist"
    folder.mkdir()
    executable = folder / "MoboCam-0.1.2-windows-x64.exe"
    executable.write_bytes(b"original candidate")
    executable.with_suffix(".json").write_text(
        json.dumps({"version": "0.1.2", "executable": executable.name})
    )
    with zipfile.ZipFile(executable.with_suffix(".zip"), "w") as archive:
        archive.writestr("MoboCam/THIRD-PARTY-NOTICES.txt", "synthetic license fixture")
    monkeypatch.setattr(release, "verify_folder", Mock())
    monkeypatch.setattr(release, "validate_assets", Mock())
    monkeypatch.setattr(release, "signature", Mock(side_effect=ValueError("Invalid signature")))
    with pytest.raises(ValueError, match="Invalid signature"):
        release.finalize(tmp_path, "signpath", tmp_path / "untrusted.exe", "CN=Example Publisher")
    assert executable.read_bytes() == b"original candidate"


def test_release_rejects_unexpected_downloads(release, tmp_path):
    """A file left from a different release or local session cannot be uploaded by a wildcard."""
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.1.2"', encoding="utf-8")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist/unexpected.txt").write_text("not a release asset", encoding="utf-8")
    with pytest.raises(ValueError, match="expected downloads"):
        release.validate_assets(tmp_path)
