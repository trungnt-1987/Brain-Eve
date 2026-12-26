# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""One TLS context for every outgoing HTTP client (v0.1.34)."""

from __future__ import annotations

import asyncio
import re
import ssl
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from ipaddress import ip_address
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from eve.core.tls import shared_tls
from eve.providers.http import make_client
from eve.tools import web

EVE = Path(web.__file__).parents[1]


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("eve.core.tls._contexts", {})
    for name in ("SSL_CERT_FILE", "SSL_CERT_DIR", "HTTPS_PROXY", "https_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def private_site(tmp_path: Path) -> Iterator[tuple[str, Path]]:
    """An https site whose certificate only a file of ours vouches for."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Eve test")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]), True)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
        .sign(key, hashes.SHA256())
    )
    ca, pem = tmp_path / "ca.pem", tmp_path / "key.pem"
    ca.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    pem.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )

    class Answer(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args: object) -> None:
            pass

    class Quiet(HTTPServer):
        def handle_error(self, *args: object) -> None:
            pass  # a client that does not trust the certificate hangs up

    server = Quiet(("127.0.0.1", 0), Answer)
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(ca, pem)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"https://127.0.0.1:{server.server_port}/", ca
    server.shutdown()
    server.server_close()


def test_clients_share_one_context(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[ssl.SSLContext] = []
    real = httpx.create_ssl_context

    def build(**kw: Any) -> ssl.SSLContext:
        built.append(real(**kw))
        return built[-1]

    monkeypatch.setattr(httpx, "create_ssl_context", build)
    threads = [threading.Thread(target=shared_tls) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for _ in range(5):
        make_client(5.0, None)
    assert len(built) == 1
    assert shared_tls().verify_mode is ssl.CERT_REQUIRED
    assert shared_tls().check_hostname is True


def test_a_certificate_file_of_the_owner_still_counts(
    private_site: tuple[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    url, ca = private_site

    async def get() -> int:
        async with make_client(5.0, None) as client:
            return (await client.get(url)).status_code

    with pytest.raises(httpx.ConnectError, match="CERTIFICATE_VERIFY_FAILED"):
        asyncio.run(get())
    monkeypatch.setenv("SSL_CERT_FILE", str(ca))
    # Twice, from two event loops: nothing of the first is left in the context.
    assert [asyncio.run(get()) for _ in range(2)] == [200, 200]
    # A client that does not read the environment (web pages) does not take it from there.
    with (
        httpx.Client(trust_env=False, verify=shared_tls(trust_env=False)) as client,
        pytest.raises(httpx.ConnectError, match="CERTIFICATE_VERIFY_FAILED"),
    ):
        client.get(url)


def test_every_client_uses_it() -> None:
    """A client made without ``verify=shared_tls()`` reads all certificates again."""
    call = re.compile(r"httpx\.(?:AsyncClient|Client|get|post|request|stream)\(")
    found = 0
    for file in EVE.rglob("*.py"):
        text = file.read_text(encoding="utf-8")
        for match in call.finditer(text):
            end, depth = match.end(), 1
            while depth:
                depth += {"(": 1, ")": -1}.get(text[end], 0)
                end += 1
            args = text[match.end() : end]
            wanted = "(trust_env=False)" if "trust_env=False" in args else "()"
            assert f"verify=shared_tls{wanted}" in args, f"{file.name}: {args}"
            found += 1
    assert found >= 20
