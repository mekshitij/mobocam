"""HTTP bootstrap, loopback-only PC dashboard and HTTPS camera listeners."""

import asyncio
import io
import json
import math
import secrets
import time
from collections import deque
from urllib.parse import urlsplit

import qrcode
from aiohttp import WSMsgType, web
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from qrcode.image.svg import SvgPathImage

from .config import (
    AUTH_TIMEOUT,
    HEARTBEAT,
    LOOPBACKS,
    MAX_AUTHENTICATING,
    MAX_MESSAGE,
    MAX_MESSAGES_PER_SECOND,
    WEB,
)
from .hub import Hub, Peer
from .storage import load_tokens, tls_identity

ASSETS = {"common.js", "phone.js", "viewer.js", "control.js", "style.css", "camera-controls.json"}
PRIVATE_PATHS = {"/control", "/connect", "/connection.json", "/qr.svg", "/control-ws"}
SAFE_METHODS = {"GET", "HEAD"}


def reject_constant(value):
    """Reject non-standard JSON numeric constants.

    Args:
        value (str): Example: 'NaN'; rejected token.
    Exception:
        ValueError: Always, because NaN and infinities are not valid protocol values.
    """
    raise ValueError("Non-finite JSON values are not accepted.")


def decode_message(message):
    """Decode a JSON object without permitting non-finite values or other root types.

    Args:
        message (str): Example: '{"type":"state"}'; browser message text.
    Returns:
        dict: Parsed protocol message.
    Exception:
        ValueError: Input is malformed JSON or not an object.
    """
    result = json.loads(message, parse_constant=reject_constant, parse_float=finite_float)
    if not isinstance(result, dict):
        raise ValueError("A protocol message must be an object.")
    return result


def finite_float(value):
    """Reject exponent overflow in otherwise valid JSON numeric literals.

    Args:
        value (str): Example: '1e9999'; raw JSON numeric token.
    Returns:
        float: A finite decoded number.
    Exception:
        ValueError: The token overflows to infinity.
    """
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite JSON values are not accepted.")
    return number


class Runtime:
    """Hold one server's shared private identity and active camera session.

    Args:
        config (Config): Validated listener and state-directory configuration.
    """

    def __init__(self, config):
        """Load state once while the caller holds the private directory lock."""
        self.config = config
        self.tokens = load_tokens(config.state_dir)
        self.tls, self.ca = tls_identity(config.state_dir, config.addresses)
        self.hub = Hub()
        self.authenticating = 0

    def connection_info(self):
        """Build private pairing URLs without sending them to logs.

        Returns:
            dict: QR targets and PC-only access links.
        """
        config = self.config
        base = f"http://localhost:{config.http_port}"
        return {
            "connections": [
                {
                    "address": address,
                    "camera": f"https://{address}:{config.tls_port}/#" + self.tokens["send"],
                    "certificate": f"http://{address}:{config.http_port}/ca.cer",
                }
                for address in config.addresses
            ],
            "viewer": base + "/view#" + self.tokens["view"],
            "control": base + "/control#" + self.tokens["control"],
            "fingerprint": x509.load_der_x509_certificate(self.ca).fingerprint(hashes.SHA256()).hex(),
        }


def create_app(runtime, side):
    """Create one listener app with shared routing and explicit trust boundaries.

    Args:
        runtime (Runtime): Shared identity and session hub.
        side (str): Example: 'pc'; either 'pc' HTTP or 'phone' HTTPS.
    Returns:
        web.Application: Application ready for AppRunner or aiohttp test utilities.
    Exception:
        ValueError: An unknown listener role is requested.
    """
    if side not in {"pc", "phone"}:
        raise ValueError("Unknown listener side.")
    config = runtime.config
    allowed_hosts = set(config.addresses) | {"localhost", *LOOPBACKS}

    @web.middleware
    async def guard(request, handler):
        """Keep all PC control paths on loopback and reject untrusted Host headers."""
        try:
            try:
                host = urlsplit("//" + request.host).hostname
            except ValueError:
                host = None
            if host not in allowed_hosts:
                raise web.HTTPForbidden(text="Unrecognized host.")
            if request.method not in SAFE_METHODS:
                raise web.HTTPMethodNotAllowed(request.method, sorted(SAFE_METHODS))
            local_pc = side == "pc" and request.remote in LOOPBACKS
            if side == "phone" and not request.secure:
                raise web.HTTPForbidden(text="The phone camera requires HTTPS.")
            if request.path in PRIVATE_PATHS and not local_pc:
                raise web.HTTPForbidden(text="Open the control dashboard on this computer.")
            if side == "pc" and request.path != "/ca.cer" and not local_pc:
                raise web.HTTPForbidden(text="PC endpoints are restricted to loopback.")
            response = await handler(request)
        except web.HTTPException as error:
            response = web.Response(
                status=error.status, reason=error.reason, text=error.text, headers=error.headers
            )
        if not response.prepared:
            ancestors = "'self'" if request.path == "/view" else "'none'"
            response.headers.update(
                {
                    "Cache-Control": "no-store",
                    "Referrer-Policy": "no-referrer",
                    "X-Content-Type-Options": "nosniff",
                    "Cross-Origin-Resource-Policy": "same-origin",
                    "Permissions-Policy": "camera=(self), microphone=(self)",
                    "Content-Security-Policy": "default-src 'self'; connect-src 'self'; "
                    "media-src 'self' blob:; frame-src 'self'; object-src 'none'; base-uri 'none'; "
                    f"frame-ancestors {ancestors}",
                }
            )
        return response

    async def page(request):
        """Serve a fixed asset allowlist, public CA, or loopback-only pairing data."""
        path = request.path
        if path == "/ca.cer":
            return web.Response(body=runtime.ca, content_type="application/x-x509-ca-cert")
        if path == "/connection.json":
            return web.json_response(runtime.connection_info())
        if path == "/qr.svg":
            kind = request.query.get("kind", "camera")
            connections = runtime.connection_info()["connections"]
            try:
                index = int(request.query.get("index", "0"))
            except ValueError:
                raise web.HTTPBadRequest(text="Invalid QR selection.") from None
            if kind not in {"camera", "certificate"} or not 0 <= index < len(connections):
                raise web.HTTPBadRequest(text="Invalid QR selection.")
            output = io.BytesIO()
            qrcode.make(connections[index][kind], image_factory=SvgPathImage).save(output)
            return web.Response(body=output.getvalue(), content_type="image/svg+xml")
        if path in {"/connect", "/"} and side == "pc":
            raise web.HTTPFound("/control")
        if path == "/":
            name = "phone.html"
        elif path == "/control":
            name = "control.html"
        elif path == "/view" and side == "pc":
            name = "viewer.html"
        else:
            name = path.lstrip("/")
            if name not in ASSETS:
                raise web.HTTPNotFound()
        return web.FileResponse(WEB / name)

    async def socket_handler(request):
        """Authenticate before registration and enforce role, size and message-rate limits."""
        expected_origin = f"{request.scheme}://{request.host}"
        if request.headers.get("Origin") != expected_origin:
            raise web.HTTPForbidden(text="Unrecognized WebSocket origin.")
        if runtime.authenticating >= MAX_AUTHENTICATING:
            raise web.HTTPServiceUnavailable(text="Too many connections are waiting for authentication.")
        runtime.authenticating += 1
        authenticating = True
        peer = None
        ws = web.WebSocketResponse(max_msg_size=MAX_MESSAGE, heartbeat=HEARTBEAT, timeout=3)
        role = "control" if request.path == "/control-ws" else ("send" if side == "phone" else "view")
        try:
            await ws.prepare(request)
            first = await asyncio.wait_for(ws.receive(), AUTH_TIMEOUT)
            if first.type != WSMsgType.TEXT:
                raise ValueError("Authentication requires JSON text.")
            token = decode_message(first.data).get("token")
            if not isinstance(token, str) or not secrets.compare_digest(token, runtime.tokens[role]):
                raise ValueError("Invalid access link.")
            runtime.authenticating -= 1
            authenticating = False
            peer = Peer(ws, role)
            await runtime.hub.register(peer)
            timestamps = deque()
            async for message in ws:
                if message.type in {WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR}:
                    break
                if message.type != WSMsgType.TEXT:
                    raise ValueError("Binary messages are not accepted.")
                now = time.monotonic()
                while timestamps and timestamps[0] < now - 1:
                    timestamps.popleft()
                timestamps.append(now)
                if len(timestamps) > MAX_MESSAGES_PER_SECOND:
                    raise ValueError("Message rate exceeded.")
                await runtime.hub.handle(peer, decode_message(message.data))
        except (ValueError, TypeError, KeyError, RecursionError, TimeoutError) as error:
            if ws.prepared and not ws.closed:
                await ws.close(code=1008, message=str(error).encode()[:120])
        except ConnectionError:
            pass
        finally:
            if authenticating:
                runtime.authenticating -= 1
            if peer is not None:
                await runtime.hub.unregister(peer)
        return ws

    async def shutdown(app):
        """Close upgraded connections before aiohttp waits for request handlers."""
        await runtime.hub.close()

    app = web.Application(middlewares=[guard], client_max_size=MAX_MESSAGE)
    for route in ("/", "/view", "/control", "/connect", "/ca.cer", "/connection.json", "/qr.svg"):
        app.router.add_get(route, page)
    for name in ASSETS:
        app.router.add_get("/" + name, page)
    app.router.add_get("/ws", socket_handler)
    app.router.add_get("/control-ws", socket_handler)
    app.on_shutdown.append(shutdown)
    return app


async def serve(runtime, ready=None):
    """Run both listener sides and clean up partial startup or shutdown safely.

    Args:
        runtime (Runtime): Shared configured identity and session hub.
        ready (Callable | None): Optional callback after both listeners start successfully.
    """
    runners = []
    try:
        for side, port in (("pc", runtime.config.http_port), ("phone", runtime.config.tls_port)):
            runner = web.AppRunner(create_app(runtime, side), access_log=None)
            runners.append(runner)
            await runner.setup()
            addresses = ("0.0.0.0",) if side == "pc" else runtime.config.addresses
            for address in addresses:
                await web.TCPSite(
                    runner, address, port, ssl_context=runtime.tls if side == "phone" else None
                ).start()
        if ready is not None:
            ready()
        await asyncio.Event().wait()
    finally:
        for runner in reversed(runners):
            await runner.cleanup()
