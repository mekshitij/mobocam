"""Private runtime identities; no keys or access tokens belong in release archives."""

import datetime as dt
import ipaddress
import json
import os
import re
import secrets
import ssl
from contextlib import contextmanager
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from filelock import FileLock

from .config import CERT_DAYS, ROLES

TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")
EXPIRY_MARGIN = dt.timedelta(days=1)
CLOCK_MARGIN = dt.timedelta(minutes=5)
RSA_BITS = 2048
PUBLIC_EXPONENT = 65537


def atomic_write(path, data):
    """Replace one private file atomically using a same-directory temporary file.

    Args:
        path (Path): Example: Path('state/access.json'); destination file.
        data (bytes): Example: b'{}'; complete new content.
    Exception:
        OSError: Creation, flushing or replacement fails.
    """
    temporary = path.with_name(path.name + "." + secrets.token_hex(8) + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def load_tokens(folder, reset=False):
    """Reuse private access links and migrate the prototype without changing old URLs.

    Args:
        folder (Path): Example: Path('state'); private state directory under an owned lock.
        reset (bool): Example: False; explicitly replace all tokens when True.
    Returns:
        dict[str, str]: Separate sender, viewer and PC-controller tokens.
    Exception:
        ValueError: Existing tokens are malformed; they are left untouched.
    """
    path = folder / "access.json"
    if path.exists() and not reset:
        tokens = json.loads(path.read_text(encoding="utf-8"))
        if (
            not isinstance(tokens, dict)
            or set(tokens) not in ({"send", "view"}, set(ROLES))
            or any(
                not isinstance(value, str) or not TOKEN_PATTERN.fullmatch(value) for value in tokens.values()
            )
            or len(set(tokens.values())) != len(tokens)
        ):
            raise ValueError("Invalid private access.json. Restore it or explicitly reset links.")
    else:
        tokens = {}
    changed = False
    for role in ROLES:
        if role not in tokens:
            tokens[role] = secrets.token_urlsafe(32)
            changed = True
    if changed:
        atomic_write(path, json.dumps(tokens).encode())
    return tokens


def tls_identity(folder, addresses):
    """Reuse a valid identity or issue a short-lived local certificate for selected IPs.

    Args:
        folder (Path): Example: Path('state'); locked private state directory.
        addresses (tuple[str, ...]): Example: ('192.168.1.5',); certificate IP SANs.
    Returns:
        tuple[ssl.SSLContext, bytes]: Server TLS context and public DER CA certificate.
    Exception:
        OSError: Private files cannot be read or written.
        ssl.SSLError: An existing certificate and key do not form a usable identity.
    """
    certificate_path = folder / "server.pem"
    key_path = folder / "server-key.pem"
    ca_path = folder / "ca.cer"
    expected = {ipaddress.ip_address(address) for address in addresses}
    now = dt.datetime.now(dt.timezone.utc)
    try:
        certificate = x509.load_pem_x509_certificate(certificate_path.read_bytes())
        ca = x509.load_der_x509_certificate(ca_path.read_bytes())
        sans = set(
            certificate.extensions.get_extension_for_class(
                x509.SubjectAlternativeName
            ).value.get_values_for_type(x509.IPAddress)
        )
        valid = (
            sans == expected
            and key_path.exists()
            and certificate.not_valid_after_utc > now + EXPIRY_MARGIN
            and certificate.not_valid_before_utc <= now
            and ca.not_valid_after_utc > now + EXPIRY_MARGIN
            and certificate.extensions.get_extension_for_class(
                x509.AuthorityKeyIdentifier
            ).value.key_identifier
            == ca.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest
        )
    except (OSError, ValueError, x509.ExtensionNotFound):
        valid = False
    if not valid:
        ca_key = rsa.generate_private_key(public_exponent=PUBLIC_EXPONENT, key_size=RSA_BITS)
        key = rsa.generate_private_key(public_exponent=PUBLIC_EXPONENT, key_size=RSA_BITS)
        ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "MoboCam Local CA")])
        ca = (
            x509.CertificateBuilder()
            .subject_name(ca_name)
            .issuer_name(ca_name)
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - CLOCK_MARGIN)
            .not_valid_after(now + dt.timedelta(days=CERT_DAYS))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
            )
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=True,
                    crl_sign=True,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .sign(ca_key, hashes.SHA256())
        )
        certificate = (
            x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, addresses[0])]))
            .issuer_name(ca_name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - CLOCK_MARGIN)
            .not_valid_after(now + dt.timedelta(days=CERT_DAYS))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
            )
            .add_extension(
                x509.SubjectAlternativeName([x509.IPAddress(ip) for ip in sorted(expected)]), critical=False
            )
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(ca_key, hashes.SHA256())
        )
        atomic_write(
            key_path,
            key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            ),
        )
        atomic_write(certificate_path, certificate.public_bytes(serialization.Encoding.PEM))
        atomic_write(ca_path, ca.public_bytes(serialization.Encoding.DER))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certificate_path, key_path)
    return context, ca.public_bytes(serialization.Encoding.DER)


@contextmanager
def private_state(folder):
    """Hold exclusive ownership of a private runtime directory for one server process.

    Args:
        folder (Path): Example: Path('state'); runtime identity location.
    Yields:
        Path: Resolved state folder while the server lock is held.
    Exception:
        filelock.Timeout: Another process already owns this runtime state.
    """
    folder = Path(folder).expanduser().resolve()
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    with FileLock(folder / "server.lock", timeout=0):
        yield folder
