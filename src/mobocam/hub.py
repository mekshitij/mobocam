"""Bounded signaling, independent receivers, and authenticated PC camera commands."""

import asyncio
import json
from dataclasses import dataclass, field

from aiohttp import web

from .config import (
    COMMAND_TIMEOUT,
    MAX_COMMANDS_PER_CONTROLLER,
    MAX_CONTROLLERS,
    MAX_PENDING,
    MAX_RECEIVERS,
    MAX_STATE,
)
from .protocol import MAX_REQUEST_ID, SPEC, request_id, validate_command

SEND_TIMEOUT = 5
STATE_FIELDS = {
    "capturing",
    "opening",
    "allowed",
    "everStarted",
    "config",
    "settings",
    "capabilities",
    "videoEnabled",
    "audioEnabled",
    "error",
    "warning",
}


@dataclass(eq=False)
class Peer:
    """Represent one authenticated socket with serialized writes.

    Args:
        ws (web.WebSocketResponse): The authenticated browser connection.
        role (str): Example: 'view'; granted connection role.
        id (str): Example: 'a12'; unique routing identifier.
    """

    ws: web.WebSocketResponse
    role: str
    id: str = field(default_factory=request_id)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    commands: set = field(default_factory=set)

    async def send(self, message):
        """Send bounded-time JSON without allowing two tasks to interleave writes.

        Args:
            message (dict): Example: {'type': 'waiting'}; protocol message.
        Returns:
            bool: Whether the message was sent successfully.
        """
        try:
            async with asyncio.timeout(SEND_TIMEOUT):
                async with self.lock:
                    if self.ws.closed:
                        return False
                    await self.ws.send_json(message)
                    return True
        except (ConnectionError, RuntimeError, TimeoutError):
            return False


class Hub:
    """Own one phone, multiple viewers and bounded PC-controller commands."""

    def __init__(self):
        """Initialize session routing without starting background tasks."""
        self.sender = None
        self.receivers = {}
        self.controllers = {}
        self.pending = {}
        self.session = request_id()
        self.state = {"capturing": False, "allowed": False, "everStarted": False}
        self.display = {
            "mirror": False,
            "rotation": 0,
            "fit": "contain",
            **{key: definition["default"] for key, definition in SPEC["display"].items()},
        }
        self.closing = False

    def snapshot(self):
        """Describe camera and viewer state for local controllers.

        Returns:
            dict: Current connection status, browser capabilities and display settings.
        """
        return {
            **self.state,
            "online": self.sender is not None,
            "receivers": len(self.receivers),
            "display": dict(self.display),
        }

    async def broadcast(self, peers, message):
        """Notify a stable peer snapshot; slow clients have bounded send time.

        Args:
            peers (Iterable[Peer]): Current recipients, copied before awaiting.
            message (dict): Example: {'type': 'state'}; safe protocol content.
        """
        await asyncio.gather(*(peer.send(message) for peer in list(peers)))

    async def publish(self):
        """Publish the latest camera state to all connected PC controllers."""
        await self.broadcast(self.controllers.values(), {"type": "state", "state": self.snapshot()})

    async def register(self, peer):
        """Reserve a role before awaiting and notify viewers with a fresh session.

        Args:
            peer (Peer): The newly authenticated browser connection.
        Exception:
            ValueError: The sender role or bounded receiver/controller capacity is occupied.
        """
        if self.closing:
            raise ValueError("Server is shutting down.")
        if peer.role == "send":
            if self.sender is not None:
                raise ValueError("A phone is already connected. Close its other camera tab first.")
            self.sender = peer
            self.session = request_id()
            existing_receivers = list(self.receivers.values())
            await peer.send({"type": "registered", "session": self.session, "display": self.display})
            for receiver in existing_receivers:
                if self.sender is peer and self.receivers.get(receiver.id) is receiver:
                    await self.ready(receiver)
        elif peer.role == "view":
            if len(self.receivers) >= MAX_RECEIVERS:
                raise ValueError("Receiver limit reached. Close an unused preview or browser source.")
            self.receivers[peer.id] = peer
            if self.sender is not None:
                await self.ready(peer)
            else:
                await peer.send({"type": "waiting", "display": self.display})
        else:
            if len(self.controllers) >= MAX_CONTROLLERS:
                raise ValueError("Too many PC control tabs are open.")
            self.controllers[peer.id] = peer
        await self.publish()

    async def ready(self, receiver):
        """Announce a receiver before asking the current phone to create its offer.

        Args:
            receiver (Peer): Receiver reserved in this hub.
        """
        sender = self.sender
        session = self.session
        peer_id = receiver.id
        if self.receivers.get(peer_id) is not receiver:
            return
        if sender is None:
            await receiver.send({"type": "waiting", "display": self.display})
            return
        await receiver.send({"type": "ready", "peerId": peer_id, "session": session, "display": self.display})
        if sender is self.sender and session == self.session and self.receivers.get(peer_id) is receiver:
            await sender.send({"type": "viewer-joined", "peerId": peer_id, "session": session})

    async def unregister(self, peer):
        """Remove only the exact disconnected peer and invalidate its pending work.

        Args:
            peer (Peer): Browser whose socket has closed.
        """
        if self.sender is peer:
            self.sender = None
            self.session = request_id()
            self.state = {"capturing": False, "allowed": False, "everStarted": False}
            for future in list(self.pending.values()):
                if not future.done():
                    future.set_result(
                        {"ok": False, "error": "Phone disconnected before confirming the change."}
                    )
            await self.broadcast(self.receivers.values(), {"type": "phone-left"})
        elif self.receivers.get(peer.id) is peer:
            del self.receivers[peer.id]
            if self.sender is not None:
                await self.sender.send({"type": "viewer-left", "peerId": peer.id, "session": self.session})
        elif self.controllers.get(peer.id) is peer:
            del self.controllers[peer.id]
            for task in list(peer.commands):
                task.cancel()
        await self.publish()

    async def command(self, peer, message):
        """Validate, correlate and await one PC command without exposing other clients' IDs.

        Args:
            peer (Peer): Authorized PC controller.
            message (dict): Structured command and its client request identifier.
        """
        client_id = message.get("id")
        if not isinstance(client_id, str) or not 1 <= len(client_id) <= MAX_REQUEST_ID:
            raise ValueError("Invalid control request identifier.")
        try:
            action, settings = validate_command(message)
            if action == "display":
                self.display.update(settings)
                await self.broadcast(self.receivers.values(), {"type": "display", "display": self.display})
                if self.sender is not None:
                    await self.sender.send({"type": "display", "display": self.display})
                await self.publish()
                result = {"ok": True}
            else:
                if self.sender is None:
                    raise ValueError("Connect your phone first.")
                if not self.state.get("allowed"):
                    raise ValueError("Enable PC controls on the iPhone first.")
                if len(self.pending) >= MAX_PENDING:
                    raise ValueError("Camera is busy. Wait for the current change.")
                command_id = request_id()
                future = asyncio.get_running_loop().create_future()
                self.pending[command_id] = future
                try:
                    sent = await self.sender.send(
                        {"type": "command", "id": command_id, "action": action, "settings": settings}
                    )
                    if not sent:
                        raise ValueError("Phone connection was lost.")
                    result = await asyncio.wait_for(future, COMMAND_TIMEOUT)
                finally:
                    self.pending.pop(command_id, None)
        except (ValueError, TimeoutError) as error:
            result = {"ok": False, "error": str(error) or "The phone did not confirm the change in time."}
        await peer.send({"type": "result", "id": client_id, **result})

    async def handle(self, peer, message):
        """Route only role-appropriate messages in the current phone session.

        Args:
            peer (Peer): Authenticated source of this message.
            message (dict): Decoded bounded-size JSON message.
        Exception:
            ValueError: The message is malformed or disallowed for this role.
        """
        kind = message.get("type")
        if peer.role == "control" and kind == "command":
            client_id = message.get("id")
            if not isinstance(client_id, str) or not 1 <= len(client_id) <= MAX_REQUEST_ID:
                raise ValueError("Invalid control request identifier.")
            if len(peer.commands) >= MAX_COMMANDS_PER_CONTROLLER:
                await peer.send(
                    {
                        "type": "result",
                        "id": client_id,
                        "ok": False,
                        "error": "Wait for the current camera change.",
                    }
                )
                return
            task = asyncio.create_task(self.command(peer, message))
            peer.commands.add(task)
            task.add_done_callback(peer.commands.discard)
            return
        if peer.role == "send" and self.sender is peer:
            if kind == "renegotiate":
                self.session = request_id()
                existing_receivers = list(self.receivers.values())
                await peer.send({"type": "registered", "session": self.session, "display": self.display})
                for receiver in existing_receivers:
                    if self.sender is peer and self.receivers.get(receiver.id) is receiver:
                        await self.ready(receiver)
                return
            if kind == "media-stopped":
                await self.broadcast(self.receivers.values(), {"type": "media-stopped"})
                return
            if kind == "state":
                state = message.get("state")
                if (
                    not isinstance(state, dict)
                    or set(state) - STATE_FIELDS
                    or len(json.dumps(state)) > MAX_STATE
                ):
                    raise ValueError("Invalid camera state.")
                for key in ("capturing", "opening", "allowed", "everStarted", "videoEnabled", "audioEnabled"):
                    if key in state and type(state[key]) is not bool:
                        raise ValueError("Invalid camera state flags.")
                for key in ("config", "settings", "capabilities"):
                    if key in state and not isinstance(state[key], dict):
                        raise ValueError("Invalid camera state settings.")
                self.state = state
                await self.publish()
                return
            if kind == "result":
                future = self.pending.get(message.get("id"))
                if future is not None and not future.done():
                    error = message.get("error", "Camera could not apply this setting.")
                    future.set_result(
                        {
                            "ok": message.get("ok") is True,
                            "error": str(error)[:500] if message.get("ok") is not True else "",
                        }
                    )
                return
            if kind == "offer":
                receiver = self.receivers.get(message.get("peerId"))
                if message.get("session") != self.session or receiver is None:
                    return
                if not isinstance(message.get("sdp"), str):
                    raise ValueError("Invalid offer.")
                await receiver.send(
                    {"type": "offer", "peerId": receiver.id, "session": self.session, "sdp": message["sdp"]}
                )
                return
        if peer.role == "view" and kind == "retry" and self.receivers.get(peer.id) is peer:
            previous_id = peer.id
            del self.receivers[previous_id]
            peer.id = request_id()
            self.receivers[peer.id] = peer
            if self.sender is not None:
                await self.sender.send(
                    {"type": "viewer-left", "peerId": previous_id, "session": self.session}
                )
                await self.ready(peer)
            return
        if peer.role == "view" and kind == "answer":
            if message.get("peerId") != peer.id:
                raise ValueError("A receiver cannot answer for another receiver.")
            if message.get("session") != self.session or self.sender is None:
                return
            if not isinstance(message.get("sdp"), str):
                raise ValueError("Invalid answer.")
            await self.sender.send(
                {"type": "answer", "peerId": peer.id, "session": self.session, "sdp": message["sdp"]}
            )
            return
        raise ValueError("Message is not allowed for this connection role.")

    async def close(self):
        """Resolve pending commands and close all sockets during orderly shutdown."""
        self.closing = True
        commands = [task for peer in self.controllers.values() for task in peer.commands]
        for task in commands:
            task.cancel()
        await asyncio.gather(*commands, return_exceptions=True)
        for future in list(self.pending.values()):
            if not future.done():
                future.set_result({"ok": False, "error": "Server is shutting down."})
        peers = [*self.receivers.values(), *self.controllers.values()]
        if self.sender is not None:
            peers.append(self.sender)
        await asyncio.gather(*(peer.ws.close(code=1001) for peer in peers), return_exceptions=True)
