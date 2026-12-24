"""Test a relocated Windows EXE with no Python or Node executable on its PATH."""

import argparse
import asyncio
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from aiohttp import ClientSession, TCPConnector

ASSETS = (
    "/control",
    "/view",
    "/common.js",
    "/phone.js",
    "/control.js",
    "/viewer.js",
    "/style.css",
    "/camera-controls.json",
    "/qr.svg",
)


def stop_console(process):
    """Send Ctrl+C from a helper attached to the owned hidden test console.

    Args:
        process (Popen): Owned process with its own console; no user console is signaled.
    """
    helper = (
        "import ctypes,sys; k=ctypes.WinDLL('kernel32',use_last_error=True); "
        "k.FreeConsole(); "
        "assert k.AttachConsole(int(sys.argv[1])), ctypes.get_last_error(); "
        "assert k.SetConsoleCtrlHandler(None,True); "
        "assert k.GenerateConsoleCtrlEvent(0,0), ctypes.get_last_error(); "
        "k.FreeConsole()"
    )
    subprocess.run([sys.executable, "-c", helper, str(process.pid)], check=True, timeout=10)


async def protocol(pc, phone, state):
    """Check authenticated role sockets over HTTP and certificate-verified HTTPS.

    Args:
        pc (str): Isolated loopback HTTP origin.
        phone (str): Isolated loopback HTTPS origin.
        state (Path): Private state created by the executable under test.
    """
    tokens = json.loads((state / "access.json").read_text())
    # ca.cer is DER; retain certificate and hostname validation.
    trust = ssl.create_default_context(cadata=ssl.DER_cert_to_PEM_cert((state / "ca.cer").read_bytes()))
    async with ClientSession(connector=TCPConnector(ssl=trust)) as client:
        async with client.get(phone + "/") as response:
            assert response.status == 200 and "MoboCam" in await response.text()
        async with client.get(phone + "/connection.json") as response:
            assert response.status == 403
        async with client.ws_connect(pc + "/control-ws", origin=pc) as controller:
            await controller.send_json({"token": tokens["control"]})
            assert (await controller.receive_json(timeout=5))["type"] == "state"
        async with client.ws_connect(phone + "/ws", origin=phone) as sender:
            await sender.send_json({"token": tokens["send"]})
            assert (await sender.receive_json(timeout=5))["type"] == "registered"


def wait_ready(process, origin):
    """Wait at most thirty seconds for the owned process to serve its dashboard.

    Args:
        process (Popen): Executable being tested.
        origin (str): Isolated HTTP origin.
    Returns:
        dict: Private bootstrap identity, never printed by this test.
    """
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("The standalone executable stopped before startup completed.")
        try:
            with urlopen(origin + "/connection.json", timeout=1) as response:
                return json.load(response)
        except OSError:
            time.sleep(0.2)
    raise TimeoutError("The standalone executable did not become ready.")


def smoke(executable, http_port, https_port):
    """Run isolated startup, persistence, HTTPS, assets and role-protocol checks.

    Args:
        executable (Path): Completed standalone Windows x64 artifact.
        http_port (int): Unused local HTTP test port.
        https_port (int): Unused local HTTPS test port.
    """
    if sys.platform != "win32":
        raise RuntimeError("The executable smoke test requires Windows.")
    environment = os.environ.copy()
    environment["PATH"] = os.pathsep.join(
        [str(Path(os.environ["SystemRoot"]) / "System32"), os.environ["SystemRoot"]]
    )
    for name in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        environment.pop(name, None)
    with tempfile.TemporaryDirectory(prefix="MoboCam standalone test ") as folder:
        root = Path(folder)
        app = root / "MoboCam.exe"
        state = root / "private state"
        shutil.copyfile(executable, app)
        version = subprocess.check_output(
            [str(app), "--version"], cwd=root, env=environment, timeout=30, text=True
        ).strip()
        licenses = subprocess.check_output(
            [str(app), "--licenses"],
            cwd=root,
            env=environment,
            timeout=30,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert all(name in licenses for name in ("MoboCam", "CPython", "OpenSSL", "PyInstaller"))
        pc, phone = f"http://localhost:{http_port}", f"https://127.0.0.1:{https_port}"
        identity = None
        for _ in range(2):
            with (root / "process.log").open("wb") as log:
                startup = subprocess.STARTUPINFO()
                startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startup.wShowWindow = subprocess.SW_HIDE
                process = subprocess.Popen(
                    [
                        str(app),
                        "--no-open",
                        "--ip",
                        "127.0.0.1",
                        "--http-port",
                        str(http_port),
                        "--https-port",
                        str(https_port),
                        "--state-dir",
                        str(state),
                    ],
                    cwd=root,
                    env=environment,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NEW_CONSOLE,
                    startupinfo=startup,
                )
                try:
                    bootstrap = wait_ready(process, pc)
                    if identity is not None:
                        assert bootstrap == identity, "Pairing identity changed across restart."
                    identity = bootstrap
                    for route in ASSETS:
                        with urlopen(pc + route, timeout=5) as response:
                            assert response.status == 200 and response.read()
                    asyncio.run(protocol(pc, phone, state))
                    assert not (root / "access.json").exists()
                finally:
                    if process.poll() is None:
                        stop_console(process)
                    try:
                        process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        subprocess.run(
                            [
                                str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"),
                                "/PID",
                                str(process.pid),
                                "/T",
                                "/F",
                            ],
                            check=False,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                        process.wait(timeout=10)
                        raise RuntimeError("Executable did not shut down gracefully.") from None
                    assert process.returncode == 0, (root / "process.log").read_text(errors="replace")
        print(
            f"MoboCam {version}: relocated EXE, runtime-free PATH, assets, TLS, role sockets, "
            "persistent pairing and graceful restart passed."
        )


def main():
    """Run the smoke test on explicitly selected unused local ports."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--http-port", type=int, default=18082)
    parser.add_argument("--https-port", type=int, default=18445)
    args = parser.parse_args()
    smoke(args.executable.resolve(), args.http_port, args.https_port)


if __name__ == "__main__":
    main()
