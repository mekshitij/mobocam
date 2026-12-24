"""Export the currently installed runtime dependency closure as tested version pins."""

from importlib.metadata import distribution
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]


def main():
    """Record runtime-only requirements from the tested development environment."""
    pending = [Requirement(value) for value in distribution("mobocam").requires or []]
    seen = {}
    while pending:
        requirement = pending.pop()
        if requirement.marker and not requirement.marker.evaluate({"extra": ""}):
            continue
        name = canonicalize_name(requirement.name)
        if name in seen:
            continue
        package = distribution(name)
        seen[name] = package.version
        pending.extend(Requirement(value) for value in package.requires or [])
    text = "# Tested runtime dependency pins; regenerate with python tools/export_lock.py.\n"
    text += "# Extra platform-specific packages may be harmlessly included on other CPython platforms.\n"
    text += "".join(f"{name}=={version}\n" for name, version in sorted(seen.items()))
    (ROOT / "requirements.lock").write_text(text, encoding="utf-8")
    print(f"Recorded {len(seen)} runtime dependency versions.")


if __name__ == "__main__":
    main()
