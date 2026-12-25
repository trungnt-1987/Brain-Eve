# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Cài đặt > Tài khoản: display name and profile picture (M12 D2-31)."""

from __future__ import annotations

import os
import struct
import zlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from eve.auth.avatar import InvalidAvatarError, InvalidDisplayNameError, check_png, clean_name
from eve.security.models import AuditEvent
from eve.state import AppState
from tests.conftest import login


def png(side: int = 256, height: int | None = None) -> bytes:
    """A real, tiny PNG: one grey row repeated (enough for the header checks)."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    h = side if height is None else height
    raw = b"".join(b"\x00" + b"\x80" * side for _ in range(h))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", side, h, 8, 0, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _put(client: TestClient, csrf: str, data: bytes, kind: str = "image/png") -> object:
    return client.put(
        "/api/auth/avatar",
        content=data,
        headers={"X-CSRF-Token": csrf, "Content-Type": kind},
    )


def _actions(state: AppState, action: str) -> int:
    with state.core.db.session() as session:
        return session.query(AuditEvent).filter(AuditEvent.action == action).count()


# ---- checks ------------------------------------------------------------------------------


def test_clean_name() -> None:
    assert clean_name("  Ngô   Thành  Trung ") == "Ngô Thành Trung"
    assert clean_name("   ") is None
    assert clean_name(None) is None
    with pytest.raises(InvalidDisplayNameError):
        clean_name("x" * 61)
    with pytest.raises(InvalidDisplayNameError):
        clean_name("Trung‮evil")
    with pytest.raises(InvalidDisplayNameError):
        clean_name("a​b")


def test_check_png() -> None:
    assert check_png(png(256)) == (256, 256)
    for bad in [
        b"GIF89a" + b"\x00" * 64,
        png(256, 200),
        png(32),
        png(600),
        png(256)[:-12],
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
    ]:
        with pytest.raises(InvalidAvatarError):
            check_png(bad)
    with pytest.raises(InvalidAvatarError):
        check_png(png(256) + b"\x00" * (512 * 1024))


# ---- API ---------------------------------------------------------------------------------


def test_clean_name_keeps_emoji_made_of_several_pictures() -> None:
    """QA1-005: the zero-width joiner inside one emoji is not hidden text; anywhere else it
    is still refused, like every other format character."""
    for name in (
        "Bình \U0001f469\u200d\U0001f4bb",  # woman technologist
        "\U0001f469\u200d\U0001f469\u200d\U0001f467\u200d\U0001f466 Gia đình",  # family
        "Bình \U0001f469\U0001f3fd\u200d\U0001f4bb",  # with a skin tone
        "Cờ \U0001f3f3\ufe0f\u200d\U0001f308",  # rainbow flag
        "Bình \U0001f1fb\U0001f1f3",  # flag of Việt Nam
        "\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f",  # England
    ):
        assert clean_name(name) == name
    for name in (
        "a\u200db",  # joiner between letters
        "Bình\u200d",  # at the end
        "\u200dBình",  # at the start
        "Bình \U0001f469\u200dx",  # joins a picture to a letter
        "Trung\u202eevil",  # bidi override
        "a\U000e0067b",  # tag letters outside a flag
        "\U0001f3f4\U000e0067\U000e0062",  # flag tags without their end
    ):
        with pytest.raises(InvalidDisplayNameError):
            clean_name(name)


def test_display_name_round_trip(client: TestClient, state: AppState, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    assert client.get("/api/auth/session").json()["display_name"] == ""
    saved = client.put(
        "/api/auth/profile",
        json={"display_name": " Ngô Thành Trung "},
        headers={"X-CSRF-Token": csrf},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["display_name"] == "Ngô Thành Trung"
    assert saved.json()["username"] == "trung"
    assert client.get("/api/auth/session").json()["display_name"] == "Ngô Thành Trung"
    assert _actions(state, "account.display_name") == 1
    back = client.put(
        "/api/auth/profile", json={"display_name": ""}, headers={"X-CSRF-Token": csrf}
    )
    assert back.json()["display_name"] == ""
    bad = client.put(
        "/api/auth/profile", json={"display_name": "a‮b"}, headers={"X-CSRF-Token": csrf}
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "invalid_display_name"


def test_profile_needs_csrf(client: TestClient, owner_secret: str) -> None:
    login(client, owner_secret)
    assert client.put("/api/auth/profile", json={"display_name": "x"}).status_code == 403
    assert (
        client.put(
            "/api/auth/avatar", content=png(), headers={"Content-Type": "image/png"}
        ).status_code
        == 403
    )
    assert client.delete("/api/auth/avatar").status_code == 403


def test_avatar_upload_serve_replace_remove(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    csrf = login(client, owner_secret)
    folder: Path = state.settings.data_dir / "avatars"
    first = _put(client, csrf, png(256))
    assert first.status_code == 200, first.text  # type: ignore[attr-defined]
    url = first.json()["avatar_url"]  # type: ignore[attr-defined]
    assert url.startswith("/api/auth/avatar/u")
    if os.name == "posix":  # Windows: the folder says who may open it
        assert oct(folder.stat().st_mode & 0o777) == "0o700"
    shown = client.get(url)
    assert shown.status_code == 200
    assert shown.headers["content-type"] == "image/png"
    assert shown.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in shown.headers["content-security-policy"]
    assert shown.content == png(256)
    # A new picture gets a new name; the old file is deleted and no longer served.
    second = _put(client, csrf, png(128))
    url2 = second.json()["avatar_url"]  # type: ignore[attr-defined]
    assert url2 != url
    assert client.get(url).status_code == 404
    assert len(list(folder.glob("*.png"))) == 1
    assert client.get("/api/auth/session").json()["avatar_url"] == url2
    removed = client.delete("/api/auth/avatar", headers={"X-CSRF-Token": csrf})
    assert removed.json()["avatar_url"] is None
    assert client.get(url2).status_code == 404
    assert list(folder.glob("*.png")) == []
    assert _actions(state, "account.avatar") == 3


def test_avatar_refuses_other_files(client: TestClient, state: AppState, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    svg = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
    assert _put(client, csrf, svg, "image/svg+xml").status_code == 422  # type: ignore[attr-defined]
    assert _put(client, csrf, svg).status_code == 422  # type: ignore[attr-defined]
    assert _put(client, csrf, png(256, 100)).status_code == 422  # type: ignore[attr-defined]
    big = png(256) + b"\x00" * (600 * 1024)
    assert _put(client, csrf, big).status_code == 422  # type: ignore[attr-defined]
    assert client.get("/api/auth/session").json()["avatar_url"] is None
    folder = state.settings.data_dir / "avatars"
    assert not folder.exists() or list(folder.iterdir()) == []


def test_avatar_names_cannot_reach_other_files(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    login(client, owner_secret)
    (state.settings.data_dir / "core.txt").write_text("secret")
    for name in ["..%2Fcore.txt", "core.txt", "u1-0000000000000000.png", "u1-zz.png"]:
        assert client.get(f"/api/auth/avatar/{name}").status_code == 404
    # A file in the folder that is not the current picture of an account is not served.
    folder = state.settings.data_dir / "avatars"
    folder.mkdir(mode=0o700, exist_ok=True)
    (folder / "u1-0123456789abcdef.png").write_bytes(png())
    assert client.get("/api/auth/avatar/u1-0123456789abcdef.png").status_code == 404


def test_avatar_upload_sweeps_orphans(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    csrf = login(client, owner_secret)
    folder = state.settings.data_dir / "avatars"
    folder.mkdir(mode=0o700, exist_ok=True)
    (folder / "u1-0123456789abcdef.png").write_bytes(png())
    (folder / ".u1-fedcba9876543210.png.tmp").write_bytes(b"half")
    (folder / "notes.txt").write_text("not ours")
    url = _put(client, csrf, png()).json()["avatar_url"]  # type: ignore[attr-defined]
    left = sorted(p.name for p in folder.iterdir())
    assert left == sorted([url.rsplit("/", 1)[1], "notes.txt"])


def test_avatar_needs_a_session(client: TestClient, state: AppState, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    url = _put(client, csrf, png()).json()["avatar_url"]  # type: ignore[attr-defined]
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert client.get(url).status_code == 401
