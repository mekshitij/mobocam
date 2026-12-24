"""Double-click entry point for the self-contained Windows console application."""

import sys

from .cli import main as run


def main():
    """Open the PC studio automatically and keep interactive startup errors readable."""
    try:
        run(default_open=True)
    except SystemExit as error:
        if error.code and sys.stdin is not None and sys.stdin.isatty():
            try:
                input("\nPress Enter to close MoboCam.")
            except (EOFError, KeyboardInterrupt):
                pass
        raise
