"""Integration coverage for auth, independent receivers and PC command correlation."""

import asyncio
import ssl
from contextlib import asynccontextmanager

import pytest
from aiohttp import ClientSession, TCPConnector, WSServerHandshakeError
from aiohttp.test_utils import TestServer

import mobocam.hub as hub_module
import mobocam.server as server_module
from mobocam.config import Config
from mobocam.server import Runtime, create_app

WAIT = 3


@asynccontextmanager
async def running(folder):
    """Run isolated HTTP/HTTPS test listeners with a real local certificate.

    Args:
        folder (Path): Test-private state directory.
    Yields:
        tuple: Runtime, HTTP server, HTTPS server and trusted HTTP client.
    """
    runtime = Runtime(Config(("127.0.0.1",), folder))
    pc = TestServer(create_app(runtime, "pc"))
    phone = TestServer(create_app(runtime, "phone"))
    await pc.start_server()
    await phone.start_server(ssl=runtime.tls)
    trust = ssl.create_default_context(cadata=ssl.DER_cert_to_PEM_cert(runtime.ca))
    try:
        async with ClientSession(connector=TCPConnector(ssl=trust)) as client:
            yield runtime, pc, phone, client
    finally:
        await phone.close()
        await pc.close()


async def connect(client, server, token, control=False):
    """Authenticate a browser-equivalent socket with an exact origin.

    Args:
        client (ClientSession): Trusted test HTTP session.
        server (TestServer): Intended listener.
        token (str): Role token for this test identity.
        control (bool): Whether to select the separate controller socket.
    Returns:
        ClientWebSocketResponse: Open authenticated transport.
    """
    ws = await client.ws_connect(
        server.make_url("/control-ws" if control else "/ws"), origin=str(server.make_url("/").origin())
    )
    await ws.send_json({"token": token})
    return ws


async def message(ws, kind):
    """Read a desired protocol event while allowing intervening state broadcasts.

    Args:
        ws (ClientWebSocketResponse): Test browser socket.
        kind (str): Example: 'result'; expected message type.
    Returns:
        dict: First matching event within the bounded wait.
    """
    async with asyncio.timeout(WAIT):
        while True:
            data = await ws.receive_json()
            if data.get("type") == kind:
                return data


def test_http_boundaries_and_qr(tmp_path, monkeypatch):
    """Pairing and PC control stay private while the CA remains downloadable."""

    async def case():
        """Exercise headers, private routes, fixed assets and both listener sides."""
        async with running(tmp_path) as (runtime, pc, phone, client):
            for route in ("/control", "/connection.json", "/qr.svg", "/common.js", "/camera-controls.json"):
                async with client.get(pc.make_url(route)) as response:
                    assert response.status == 200
                    assert response.headers["Cache-Control"] == "no-store"
            async with client.get(pc.make_url("/connection.json")) as response:
                assert (await response.json())["control"].endswith(runtime.tokens["control"])
            for route in ("/control", "/connection.json", "/qr.svg", "/control-ws"):
                async with client.get(phone.make_url(route)) as response:
                    assert response.status == 403
                    assert runtime.tokens["control"] not in await response.text()
            async with client.get(pc.make_url("/qr.svg?index=-1")) as response:
                assert response.status == 400
            async with client.get(pc.make_url("/qr.svg?kind=control")) as response:
                assert response.status == 400
            async with client.get(pc.make_url("/control"), headers={"Host": "untrusted.invalid"}) as response:
                assert response.status == 403
            async with client.get(pc.make_url("/.local/access.json")) as response:
                assert response.status == 404
            monkeypatch.setattr(server_module, "LOOPBACKS", set())
            for route in ("/control", "/view", "/connection.json", "/qr.svg", "/control-ws", "/ws"):
                async with client.get(pc.make_url(route)) as response:
                    assert response.status == 403
            async with client.get(pc.make_url("/ca.cer")) as response:
                assert response.status == 200 and await response.read() == runtime.ca

    asyncio.run(case())


def test_auth_origin_roles_and_rate_limits(tmp_path, monkeypatch):
    """Wrong origins, swapped role tokens and message floods fail closed."""

    async def case():
        """Exercise browser-equivalent socket policy failures."""
        async with running(tmp_path) as (runtime, pc, phone, client):
            with pytest.raises(WSServerHandshakeError) as error:
                await client.ws_connect(pc.make_url("/ws"), origin="http://untrusted.invalid")
            assert error.value.status == 403
            swapped = await connect(client, pc, runtime.tokens["send"], control=True)
            await swapped.receive(timeout=WAIT)
            assert swapped.close_code == 1008
            valid = await connect(client, pc, runtime.tokens["control"], control=True)
            await message(valid, "state")
            await valid.send_json({"type": "offer", "sdp": "invalid-role"})
            await valid.receive(timeout=WAIT)
            assert valid.close_code == 1008
            monkeypatch.setattr(server_module, "MAX_MESSAGES_PER_SECOND", 2)
            viewer = await connect(client, pc, runtime.tokens["view"])
            await message(viewer, "waiting")
            for _ in range(3):
                await viewer.send_json({"type": "retry"})
            await viewer.receive(timeout=WAIT)
            assert viewer.close_code == 1008

    asyncio.run(case())


def test_independent_receivers_and_session_routing(tmp_path):
    """A second receiver keeps OBS connected and cannot answer on its behalf."""

    async def case():
        """Exercise parallel preview/OBS negotiation and identity renewal."""
        async with running(tmp_path) as (runtime, pc, phone, client):
            first = await connect(client, pc, runtime.tokens["view"])
            await message(first, "waiting")
            sender = await connect(client, phone, runtime.tokens["send"])
            registered = await message(sender, "registered")
            ready1 = await message(first, "ready")
            await message(sender, "viewer-joined")
            second = await connect(client, pc, runtime.tokens["view"])
            ready2 = await message(second, "ready")
            await message(sender, "viewer-joined")
            assert ready1["peerId"] != ready2["peerId"]
            assert len(runtime.hub.receivers) == 2
            await sender.send_json(
                {
                    "type": "offer",
                    "peerId": ready1["peerId"],
                    "session": registered["session"],
                    "sdp": "only-first",
                }
            )
            assert (await message(first, "offer"))["sdp"] == "only-first"
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(second.receive(), 0.03)
            await first.send_json(
                {
                    "type": "answer",
                    "peerId": ready2["peerId"],
                    "session": registered["session"],
                    "sdp": "impersonation",
                }
            )
            await first.receive(timeout=WAIT)
            assert first.close_code == 1008
            await message(sender, "viewer-left")
            assert len(runtime.hub.receivers) == 1
            await second.send_json({"type": "retry"})
            replacement = await message(second, "ready")
            assert replacement["peerId"] != ready2["peerId"]
            await sender.send_json({"type": "media-stopped"})
            await message(second, "media-stopped")

    asyncio.run(case())


def test_command_confirmation_correlation_and_timeout(tmp_path, monkeypatch):
    """Separate PC tabs get only their own results; unconfirmed changes never report success."""

    async def case():
        """Exercise consent, duplicate client IDs, reverse replies and late acknowledgments."""
        async with running(tmp_path) as (runtime, pc, phone, client):
            sender = await connect(client, phone, runtime.tokens["send"])
            await message(sender, "registered")
            first = await connect(client, pc, runtime.tokens["control"], control=True)
            second = await connect(client, pc, runtime.tokens["control"], control=True)
            await message(first, "state")
            await message(second, "state")
            await first.send_json({"type": "command", "id": "same", "action": "stop"})
            assert (await message(first, "result"))["ok"] is False
            await sender.send_json({"type": "state", "state": {"allowed": True, "capturing": True}})
            while not (await message(first, "state"))["state"].get("allowed"):
                pass
            for controller, action in ((first, "pause"), (second, "stop")):
                await controller.send_json({"type": "command", "id": "same", "action": action})
            command1 = await message(sender, "command")
            command2 = await message(sender, "command")
            assert command1["id"] != command2["id"]
            for command in (command2, command1):
                await sender.send_json(
                    {
                        "type": "result",
                        "id": command["id"],
                        "ok": command["action"] == "pause",
                        "error": "stop-test",
                    }
                )
            assert (await message(first, "result"))["ok"] is True
            assert (await message(second, "result"))["error"] == "stop-test"
            monkeypatch.setattr(hub_module, "COMMAND_TIMEOUT", 0.03)
            await first.send_json({"type": "command", "id": "timeout", "action": "pause"})
            late = await message(sender, "command")
            assert (await message(first, "result"))["ok"] is False
            assert not runtime.hub.pending
            await sender.send_json({"type": "result", "id": late["id"], "ok": True})
            await sender.close()
            while (await message(first, "state"))["state"]["online"]:
                pass

    asyncio.run(case())
