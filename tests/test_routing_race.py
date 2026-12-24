"""A viewer arriving during media renewal must not get two offers for one session."""

import asyncio

from mobocam.hub import Hub


class Browser:
    """Model a backpressured authenticated browser for session-ordering coverage.

    Args:
        role (str): Example: 'send'; simulated connection role.
        peer_id (str): Example: 'phone'; stable test identifier.
    """

    def __init__(self, role, peer_id):
        """Create a message sink with optional registration backpressure."""
        self.role = role
        self.id = peer_id
        self.messages = []
        self.blocked = asyncio.Event()
        self.release = asyncio.Event()
        self.hold_registration = False

    async def send(self, message):
        """Capture messages, pausing only the selected registration event.

        Args:
            message (dict): Protocol event emitted by the hub.
        Returns:
            bool: True when delivery completes.
        """
        self.messages.append(message)
        if message["type"] == "registered" and self.hold_registration:
            self.blocked.set()
            await self.release.wait()
        return True


def test_viewer_arriving_during_media_renewal_is_announced_once():
    """An actual await boundary cannot duplicate negotiation for a newly arriving viewer."""

    async def case():
        """Add a viewer while renewal is paused inside its first network write."""
        hub = Hub()
        sender = Browser("send", "phone")
        await hub.register(sender)
        existing = Browser("view", "existing")
        await hub.register(existing)
        sender.messages.clear()
        sender.hold_registration = True
        renewal = asyncio.create_task(hub.handle(sender, {"type": "renegotiate"}))
        await sender.blocked.wait()
        arriving = Browser("view", "arriving")
        await hub.register(arriving)
        sender.release.set()
        await renewal
        joined = [message["peerId"] for message in sender.messages if message["type"] == "viewer-joined"]
        assert joined.count("arriving") == 1
        assert joined.count("existing") == 1

    asyncio.run(case())
