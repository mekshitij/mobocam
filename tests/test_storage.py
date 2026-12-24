"""Protect persistent links, prototype migration and private identity reuse."""

import json
import secrets
import ssl

import pytest
from aiohttp import ClientSession, TCPConnector, web
from aiohttp.test_utils import TestServer
from cryptography import x509
from filelock import Timeout

from mobocam.storage import load_tokens, private_state, tls_identity


def test_migrate_preserve_and_reset_links(tmp_path):
    """Adding PC controls preserves existing phone/OBS links and explicit reset revokes them."""
    original = {role: secrets.token_urlsafe(32) for role in ("send", "view")}
    path = tmp_path / "access.json"
    path.write_text(json.dumps(original))
    migrated = load_tokens(tmp_path)
    assert {role: migrated[role] for role in original} == original
    assert migrated["control"] not in original.values()
    assert load_tokens(tmp_path) == migrated
    assert not set(load_tokens(tmp_path, reset=True).values()) & set(migrated.values())


def test_corrupt_tokens_are_not_silently_replaced(tmp_path):
    """A damaged private file cannot silently invalidate a user's saved links."""
    path = tmp_path / "access.json"
    broken = '{"send":"broken"}'
    path.write_text(broken)
    with pytest.raises(ValueError):
        load_tokens(tmp_path)
    assert path.read_text() == broken


def test_private_state_excludes_a_second_process_owner(tmp_path):
    """Concurrent servers cannot replace an identity while another owns its directory."""
    with private_state(tmp_path), pytest.raises(Timeout), private_state(tmp_path):
        pass


def test_tls_identity_reused_and_validates_hostname(tmp_path):
    """A trusted local CA validates the actual TLS leaf and a restart keeps its identity."""
    import asyncio

    async def case():
        """Verify a real TLS handshake and hostname check against the public local CA."""
        context, ca = tls_identity(tmp_path, ("127.0.0.1",))
        before = (tmp_path / "server.pem").read_bytes()
        assert tls_identity(tmp_path, ("127.0.0.1",))[1] == ca
        assert (tmp_path / "server.pem").read_bytes() == before
        assert not any("ca-key" in path.name for path in tmp_path.iterdir())
        app = web.Application()

        async def ok(request):
            """Return a minimal TLS test response."""
            return web.Response(text="verified")

        app.router.add_get("/", ok)
        server = TestServer(app)
        await server.start_server(ssl=context)
        try:
            trust = ssl.create_default_context(cadata=ssl.DER_cert_to_PEM_cert(ca))
            trust.verify_flags |= ssl.VERIFY_X509_STRICT
            async with ClientSession(connector=TCPConnector(ssl=trust)) as client:
                async with client.get(server.make_url("/")) as response:
                    assert await response.text() == "verified"
        finally:
            await server.close()

    asyncio.run(case())


def test_legacy_certificate_regenerated_without_changing_pairing_links(tmp_path, monkeypatch):
    """Upgrade cached identities lacking strict TLS identifiers without resetting role tokens."""
    original_add = x509.CertificateBuilder.add_extension

    def legacy_extension(builder, extension, critical):
        """Generate the previous certificate format only for this isolated migration fixture.

        Args:
            builder (CertificateBuilder): Current synthetic certificate builder.
            extension (ExtensionType): Candidate extension from the production generator.
            critical (bool): Requested criticality flag.
        Returns:
            CertificateBuilder: Builder omitting only the legacy-missing identifiers.
        """
        if isinstance(extension, (x509.SubjectKeyIdentifier, x509.AuthorityKeyIdentifier)):
            return builder
        return original_add(builder, extension, critical)

    tokens = load_tokens(tmp_path)
    with monkeypatch.context() as legacy:
        legacy.setattr(x509.CertificateBuilder, "add_extension", legacy_extension)
        _, previous = tls_identity(tmp_path, ("127.0.0.1",))
    _, upgraded = tls_identity(tmp_path, ("127.0.0.1",))
    assert upgraded != previous
    assert load_tokens(tmp_path) == tokens
    assert tls_identity(tmp_path, ("127.0.0.1",))[1] == upgraded
