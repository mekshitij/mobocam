"""Release archives must never inherit private runtime files from a developer checkout."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("package_release", ROOT / "tools/package_release.py")
RELEASE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RELEASE)


def test_source_archive_ignores_private_state_and_rejects_credentials(tmp_path):
    """Allowlisting excludes whole private trees and refuses a bearer URL in shipped source."""
    web = tmp_path / "src/mobocam/web"
    web.mkdir(parents=True)
    (web / "phone.html").write_text("<title>MoboCam</title>")
    (tmp_path / ".local").mkdir()
    (tmp_path / ".local/access.json").write_text('{"private":true}')
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules/private.js").write_text("ignored")
    assert list(RELEASE.source_files(tmp_path)) == ["src/mobocam/web/phone.html"]
    (web / "unsafe.js").write_text("https://127.0.0.1:8443/#" + "a" * 43)
    with pytest.raises(ValueError, match="credential"):
        RELEASE.source_files(tmp_path)


def test_private_key_material_is_rejected():
    """A key accidentally pasted into a source file prevents archive creation."""
    with pytest.raises(ValueError, match="credential"):
        RELEASE.check_file(Path("src/mobocam/web/example.txt"), b"-----BEGIN " + b"PRIVATE KEY-----")


@pytest.mark.parametrize("case", ["profile", "credential-dump", "service-token", "openssh-key"])
def test_release_rejects_private_content(case):
    """Fail publication when a local profile, identity dump or credential enters ordinary source."""
    samples = {
        "profile": b"C:/" + b"Users/" + b"example-user/private/session.json",
        "credential-dump": b'{"control":"' + b"a" * 43 + b'"}',
        "service-token": b"gh" + b"p_" + b"b" * 36,
        "openssh-key": b"-----BEGIN " + b"OPENSSH PRIVATE KEY-----",
    }
    with pytest.raises(ValueError):
        RELEASE.check_file(Path("docs/example.txt"), samples[case])


@pytest.mark.parametrize(
    "name",
    [
        "tests/session.mov",
        "docs/frame.png",
        "secrets/session.pfx",
        ".env",
        "playwright-report/index.html",
        "src/mobocam/ACCESS.JSON",
        "../private.txt",
        "C:\\private.txt",
    ],
)
def test_release_rejects_recordings_private_paths_and_caches(name):
    """Reject local artifacts and unsafe archive names even when their contents appear harmless."""
    with pytest.raises(ValueError):
        RELEASE.check_file(Path(name), b"not public source")
