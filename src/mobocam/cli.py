"""Command-line startup with private-state locking and explicit error reporting."""

import argparse
import asyncio
import http.client
import ipaddress
import json
import signal
import sys
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

from filelock import Timeout
from platformdirs import user_data_path

from . import __version__
from .config import HTTP_PORT, TLS_PORT, Config
from .network import discover_addresses
from .server import Runtime, serve
from .storage import TOKEN_PATTERN, load_tokens, private_state

BOOTSTRAP_LIMIT = 64 * 1024
BOOTSTRAP_TIMEOUT = 2
NOTICES = Path(__file__).parent / "THIRD-PARTY-NOTICES.txt"


def windows_event_loop():
    """Keep Windows select waits bounded so console signals work while idle.

    Returns:
        asyncio.SelectorEventLoop: Loop that checks Python signal handlers at least four times per second.
    """
    loop = asyncio.SelectorEventLoop()

    def poll_signals():
        """Wake the Windows selector without creating background threads or network traffic."""
        loop.call_later(0.25, poll_signals)

    loop.call_soon(poll_signals)
    return loop


def open_existing(state_dir, port):
    """Reopen only a local server that presents this user's saved controller identity.

    Args:
        state_dir (Path): Private application-data directory used by the running instance.
        port (int): Example: 8080; requested local HTTP port.
    Returns:
        bool: Whether the matching running application was found and its URL shown.
    """
    connection = None
    try:
        tokens = json.loads((Path(state_dir).expanduser() / "access.json").read_text(encoding="utf-8"))
        expected = tokens.get("control")
        if not isinstance(expected, str) or not TOKEN_PATTERN.fullmatch(expected):
            return False
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=BOOTSTRAP_TIMEOUT)
        connection.request("GET", "/connection.json")
        response = connection.getresponse()
        if response.status != 200:
            return False
        body = response.read(BOOTSTRAP_LIMIT + 1)
        if len(body) > BOOTSTRAP_LIMIT:
            return False
        url = urlsplit(json.loads(body)["control"])
        if (
            url.scheme != "http"
            or url.hostname != "localhost"
            or url.port != port
            or url.path != "/control"
            or url.fragment != expected
        ):
            return False
        dashboard = f"http://localhost:{port}/control"
        print("MoboCam is already running. PC dashboard: " + dashboard, flush=True)
        webbrowser.open(dashboard)
        return True
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException):
        return False
    finally:
        if connection is not None:
            connection.close()


def main(argv=None, *, default_open=False):
    """Run the server, desktop launcher, or an explicit maintenance command.

    Args:
        argv (list[str] | None): Example: ['--version']; overrides command-line arguments in tests.
        default_open (bool): Example: True; opens the dashboard automatically for the Windows EXE.
    """
    parser = argparse.ArgumentParser(description="MoboCam — local phone camera and PC controls")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--ip", nargs="+", type=ipaddress.IPv4Address, help="Local Wi-Fi and/or USB IPv4 addresses"
    )
    parser.add_argument("--http-port", type=int, default=HTTP_PORT)
    parser.add_argument("--https-port", type=int, default=TLS_PORT)
    parser.add_argument("--state-dir", type=Path, default=user_data_path("MoboCam", appauthor=False))
    parser.add_argument(
        "--open",
        action=argparse.BooleanOptionalAction,
        default=default_open,
        help="Open the PC control dashboard after startup",
    )
    parser.add_argument(
        "--licenses", action="store_true", help="Print embedded Windows runtime license notices"
    )
    parser.add_argument(
        "--reset-links", action="store_true", help="Replace access tokens while the server is stopped"
    )
    args = parser.parse_args(argv)
    if args.licenses:
        print(
            NOTICES.read_text(encoding="utf-8")
            if NOTICES.exists()
            else "MoboCam is MIT licensed. See LICENSE and docs/DEPENDENCIES.md. "
            "The standalone Windows EXE embeds its full runtime notices here."
        )
        return
    try:
        with private_state(args.state_dir) as state_dir:
            if args.reset_links:
                load_tokens(state_dir, reset=True)
                print("Access links replaced. Start MoboCam and reconnect using the new QR and OBS link.")
                return
            if not all(1 <= port <= 65535 for port in (args.http_port, args.https_port)):
                raise ValueError("Listener ports must be between 1 and 65535.")
            addresses = (
                tuple(dict.fromkeys(str(address) for address in args.ip)) if args.ip else discover_addresses()
            )
            config = Config(addresses, state_dir, args.http_port, args.https_port)
            runtime = Runtime(config)
            dashboard = f"http://localhost:{config.http_port}/control"

            def ready():
                """Print a non-secret dashboard link only after startup succeeds."""
                print(f"MoboCam {__version__} is running.", flush=True)
                print("PC controls and phone QR: " + dashboard, flush=True)
                print("Camera addresses: " + ", ".join(config.addresses), flush=True)
                print("Ctrl+C stops the server and disconnects all cameras.", flush=True)
                if args.open:
                    webbrowser.open(dashboard)

            if sys.platform == "win32":
                previous = signal.signal(signal.SIGBREAK, signal.default_int_handler)
                try:
                    with asyncio.Runner(loop_factory=windows_event_loop) as runner:
                        runner.run(serve(runtime, ready))
                finally:
                    signal.signal(signal.SIGBREAK, previous)
            else:
                asyncio.run(serve(runtime, ready))
    except KeyboardInterrupt:
        pass
    except Timeout:
        if args.open and not args.reset_links and open_existing(args.state_dir, args.http_port):
            return
        parser.exit(1, "MoboCam is already using this state directory. Stop that instance first.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"MoboCam could not start: {error}\n")
