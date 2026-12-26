# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Pictures in chat and pictures Eve draws (v0.0.3 Đợt 5, 5D; G3-G5, K1-K3)."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import subprocess  # nosec B404  # git check-ignore in a test
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from eve.chat.attachments import AttachmentStore, image_rel_ok
from eve.chat.service import for_card
from eve.core.errors import EveError
from eve.mcp.types import Receipt, ToolContext
from eve.media.gc import PictureSweeper, plan
from eve.media.image_gen import (
    ImageLimitError,
    ImageSettings,
    ImageSettingsStore,
    NoPainterError,
    Painter,
    build_body,
)
from eve.media.image_prep import ImagePrepError, prepare_image
from eve.media.tool import image_tool
from eve.providers.anthropic_api import to_anthropic_messages
from eve.providers.base import ImagePart, Message, ProviderError, ProviderRequest, Role
from eve.providers.chatgpt import image_b64, message_items
from eve.providers.claude_code import _prompt
from eve.providers.gemini import to_gemini_contents
from eve.providers.openai_compat import to_openai_messages
from eve.providers.routing import Step
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider
from tests.test_chat import reply

PNG_1PX = base64.b64encode(
    base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="
    )
).decode()


def _user(state: AppState) -> int:
    with state.core.db.engine.connect() as conn:
        return int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())


def _photo(width: int = 3000, height: int = 2000, *, gps: bool = True) -> bytes:
    """A JPEG as a phone writes it: rotated by an EXIF tag, with a GPS position."""
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90°
    if gps:
        exif[0x8825] = {1: "N", 2: (21.0, 1.0, 30.0)}
        exif[0x010F] = "PhoneMaker"
    out = io.BytesIO()
    Image.new("RGB", (width, height), (10, 120, 200)).save(out, "JPEG", exif=exif.tobytes())
    return out.getvalue()


class SeeingProvider(FakeProvider):
    supports_images = True


# -- cleaning a picture (K1) -------------------------------------------------------------------


def test_a_photo_loses_its_metadata_is_turned_and_shrunk(tmp_path: Path) -> None:
    source = tmp_path / "photo.jpg"
    source.write_bytes(_photo())
    found = prepare_image(source, tmp_path / "clean")
    assert (found.ext, found.mime) == ("jpg", "image/jpeg")
    assert (found.width, found.height) == (1045, 1568)  # turned upright, long side 1568
    with Image.open(tmp_path / "clean.jpg") as clean:
        assert not dict(clean.getexif())  # no GPS, maker or orientation left
        assert b"PhoneMaker" not in (tmp_path / "clean.jpg").read_bytes()


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("fake.png", b"MZ\x90\x00 not a picture", "not_an_image"),
        ("broken.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 40, "unreadable"),
    ],
)
def test_what_is_not_a_picture_is_refused(
    tmp_path: Path, name: str, data: bytes, code: str
) -> None:
    source = tmp_path / name
    source.write_bytes(data)
    with pytest.raises(ImagePrepError) as caught:
        prepare_image(source, tmp_path / "clean")
    assert caught.value.code == code


def test_a_decompression_bomb_is_refused(tmp_path: Path) -> None:
    source = tmp_path / "bomb.png"
    Image.new("1", (9000, 9000)).save(source, "PNG")  # 81 Mpx, a few kB on disk
    with pytest.raises(ImagePrepError) as caught:
        prepare_image(source, tmp_path / "clean")
    assert caught.value.code == "too_large"


def test_an_animated_gif_keeps_its_first_frame_as_png(tmp_path: Path) -> None:
    source = tmp_path / "a.gif"
    frames = [Image.new("P", (40, 30), i) for i in (1, 2)]
    frames[0].save(source, save_all=True, append_images=frames[1:])
    found = prepare_image(source, tmp_path / "clean")
    assert (found.ext, found.width, found.height) == ("png", 40, 30)


# -- sending pictures (G3, G4) -----------------------------------------------------------------


def _upload(client: TestClient, headers: dict[str, str], name: str, data: bytes) -> Any:
    return client.post(f"/api/chat/attachments?name={name}", content=data, headers=headers)


def test_pictures_reach_a_model_that_sees_and_stay_with_the_chat(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    up = _upload(client, headers, "anh.jpg", _photo())
    assert up.status_code == 201, up.text
    item = up.json()
    assert (item["kind"], item["mime"]) == ("image", "image/jpeg")
    bad = _upload(client, headers, "x.png", b"not a picture at all")
    assert bad.status_code == 400
    assert bad.json()["error"]["details"]["reason"] == "unreadable"

    provider = SeeingProvider(chunks=["Một tấm ảnh xanh."])
    state.chat.registry.override("fake", lambda: provider)
    user_id = _user(state)
    events = reply(state, user_id, "Ảnh này là gì?", provider="fake", attachments=[item["id"]])
    assert events[-1]["type"] == "done"
    asked = provider.requests[0].messages[-1]
    assert len(asked.images) == 1
    assert asked.images[0].mime == "image/jpeg"
    assert item["id"] in asked.content  # the model knows the picture's id
    conv = events[-1]["conversation_id"]
    row = state.chat.messages(user_id, conv)[0].meta["attachments"][0]  # type: ignore[index]
    assert image_rel_ok(row["path"])
    assert row["path"].startswith("attachments/")
    stored = state.brain.root / row["path"]
    assert stored.is_file()
    if os.name == "posix":  # Windows: the folder says who may open it
        assert stored.stat().st_mode & 0o777 == 0o600
    check = ["git", "check-ignore", "-q", row["path"]]
    ignored = subprocess.run(check, cwd=state.brain.root, check=False)  # noqa: S603  # nosec
    assert ignored.returncode == 0  # in backups, never in git history
    assert not state.chat._is_untrusted(conv)  # the owner's own picture (bảng 5D, D3)

    # The chat shows it again, only to its owner and with a sandbox.
    shown = client.get(f"/api/chat/conversations/{conv}/images/{item['id']}")
    assert shown.status_code == 200
    assert shown.headers["content-type"] == "image/jpeg"
    assert "sandbox" in shown.headers["content-security-policy"]
    assert shown.headers["cache-control"] == "private, no-store"
    assert client.get(f"/api/chat/conversations/{conv}/images/0123456789abcdef").status_code == 404
    assert client.get(f"/api/chat/conversations/nope/images/{item['id']}").status_code == 404

    # A later question carries only a line about it, not the picture again.
    reply(state, user_id, "Còn gì nữa?", provider="fake", conversation_id=conv)
    later = provider.requests[-1].messages
    assert not any(m.images for m in later)
    assert "đã xem ở lượt trước" in later[0].content

    # Asking the first question again keeps the picture, even when its staged copy is gone.
    first_id = state.chat.messages(user_id, conv)[0].id
    store = state.chat.attachments
    assert store is not None
    for staged in store.root.iterdir():
        if staged.is_dir():
            for f in staged.iterdir():
                f.unlink()
            staged.rmdir()
    reply(
        state,
        user_id,
        "Ảnh này là gì?",
        provider="fake",
        conversation_id=conv,
        replace_from=first_id,
        attachments=[item["id"]],
    )
    assert stored.is_file()
    assert provider.requests[-1].messages[-1].images

    # Deleting the chat deletes its pictures (G4).
    state.chat.delete(user_id, conv, actor="t")
    assert not stored.exists()


def test_a_model_that_cannot_see_is_told_so(state: AppState, owner_secret: str) -> None:
    store = state.chat.attachments
    assert store is not None
    upload = store.new_upload()
    upload.write_bytes(_photo(200, 100, gps=False))
    item = store.add(upload, "a.jpg")
    provider = FakeProvider(chunks=["Em không xem được ảnh."])
    state.chat.registry.override("fake", lambda: provider)
    reply(state, _user(state), "Xem ảnh", provider="fake", attachments=[item.id])
    sent = provider.requests[0].messages[-1]
    assert not sent.images
    assert "không xem được ảnh" in sent.content


def test_at_most_four_pictures(state: AppState, owner_secret: str) -> None:
    store = state.chat.attachments
    assert store is not None
    ids = []
    for n in range(5):
        upload = store.new_upload()
        upload.write_bytes(_photo(50 + n, 40, gps=False))
        ids.append(store.add(upload, f"{n}.jpg").id)
    state.chat.registry.override("fake", lambda: SeeingProvider())
    with pytest.raises(EveError, match="too many images"):
        reply(state, _user(state), "Nhiều ảnh", provider="fake", attachments=ids)


def test_only_eve_s_own_picture_paths_are_read(tmp_path: Path) -> None:
    assert image_rel_ok("attachments/2026-12/0123456789abcdef.jpg")
    assert image_rel_ok("attachments/2026-12/eve-img-20261207-abc123.png")
    for bad in (
        "attachments/2026-12/../../secret.jpg",
        "attachments/x/a1b2c3d4e5.jpg",
        "notes/2026-12/0123456789abcdef.jpg",
        "attachments/2026-12/0123456789abcdef.svg",
    ):
        assert not image_rel_ok(bad)
    store = AttachmentStore(tmp_path / "staging", max_bytes=10_000_000)
    vault = tmp_path / "vault"
    (vault / "attachments").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (vault / "attachments" / "2026-12").symlink_to(outside)
    upload = store.new_upload()
    upload.write_bytes(_photo(30, 20, gps=False))
    item = store.add(upload, "a.jpg")
    with pytest.raises(EveError):
        store.keep_image(item.id, vault)
    assert not list(outside.iterdir())


# -- each card's own shape ---------------------------------------------------------------------


def _with_picture() -> list[Message]:
    return [Message(Role.USER, "Ảnh gì?", images=(ImagePart("image/png", PNG_1PX),))]


def test_every_card_gets_the_picture_in_its_own_shape() -> None:
    messages = _with_picture()
    openai = to_openai_messages(messages, None)
    assert openai[0]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
    anthropic = to_anthropic_messages(messages)
    assert anthropic[0]["content"][0]["source"] == {
        "type": "base64",
        "media_type": "image/png",
        "data": PNG_1PX,
    }
    request = ProviderRequest(messages=messages, model="m")
    gemini = to_gemini_contents(request)
    assert gemini[0]["parts"][0] == {"inlineData": {"mimeType": "image/png", "data": PNG_1PX}}
    items = message_items(request)
    assert items[0]["content"][1]["type"] == "input_image"
    prompt = _prompt(request)
    assert not isinstance(prompt, str)

    async def first() -> dict[str, Any]:
        async for item in prompt:
            return item
        raise AssertionError

    sent = asyncio.run(first())
    assert sent["message"]["content"][0]["type"] == "image"
    assert isinstance(_prompt(ProviderRequest(messages=[Message(Role.USER, "x")], model="m")), str)
    plain = for_card(messages, False)
    assert not plain[0].images
    assert "không xem được ảnh" in plain[0].content
    assert for_card(messages, True) is messages


# -- drawing (G5, K2, K3) ----------------------------------------------------------------------


class _Painting(FakeProvider):
    """A ChatGPT card that draws (or refuses)."""

    def __init__(self, picture: str = PNG_1PX, fail: str | None = None) -> None:
        super().__init__(name="chatgpt")
        self.picture, self.fail_kind, self.bodies = picture, fail, []  # type: ignore[var-annotated]

    async def draw(self, body: dict[str, Any]) -> str:
        self.bodies.append(body)
        if self.fail_kind:
            raise ProviderError("refused", provider="chatgpt", kind=self.fail_kind)
        return self.picture


class _Registry:
    def __init__(self, cards: list[_Painting]) -> None:
        self.cards = cards
        self.steps = [Step("chatgpt", "gpt-x", None, f"a{i}", "pin") for i in range(len(cards))]
        self.failures: list[str] = []

    def single(self, provider_id: str) -> list[Step]:
        return list(self.steps) if provider_id == "chatgpt" else []

    def build(self, step: Step) -> _Painting:
        return self.cards[self.steps.index(step)]

    def failed(self, step: Step, error: EveError, *, chat: bool = False) -> bool:
        self.failures.append(getattr(error, "kind", ""))
        return getattr(error, "kind", "") == "limit"


def _painter(state: AppState, cards: list[_Painting], cap: int = 30) -> Painter:
    settings = ImageSettingsStore(None)
    settings.save(ImageSettings(daily_max=cap), "t")
    return Painter(
        _Registry(cards),
        state.brain.root,
        state.paths.root / "image-usage.json",
        settings,
        state.audit,
    )


def test_the_day_of_the_limit_is_the_owners(state: AppState) -> None:
    """DEV5-11: "30 ảnh mỗi ngày" started again at 07:00 in Vietnam (midnight UTC)."""
    painter = _painter(state, [_Painting()])
    assert state.painter.zone() == state.jobs.tasks.tz
    painter.zone = lambda: ZoneInfo("Asia/Ho_Chi_Minh")
    painter.clock = lambda: datetime(2026, 12, 26, 16, 59, tzinfo=UTC)  # 23:59
    painter._take_one()
    assert painter.used_today() == 1
    painter.clock = lambda: datetime(2026, 12, 26, 17, 1, tzinfo=UTC)  # 00:01 the next day
    assert painter.used_today() == 0
    painter._take_one()
    painter.clock = lambda: datetime(2026, 12, 27, 0, 30, tzinfo=UTC)  # 07:30, the same day
    assert painter.used_today() == 1


def test_drawing_saves_a_png_counts_it_and_moves_on_after_a_limit(state: AppState) -> None:
    tired, fresh = _Painting(fail="limit"), _Painting()
    painter = _painter(state, [tired, fresh], cap=2)
    drawn = asyncio.run(painter.draw("Con mèo", aspect="portrait", actor="trung"))
    assert drawn.path.startswith("attachments/")
    assert drawn.path.endswith(".png")
    assert (state.brain.root / drawn.path).read_bytes().startswith(b"\x89PNG")
    assert drawn.row()["width"] == 1024
    assert drawn.row()["height"] == 1536
    body = fresh.bodies[0]
    assert body["tools"][0]["size"] == "1024x1536"
    assert body["tools"][0]["quality"] == "medium"
    assert painter.used_today() == 1
    # A failure does not count; the limit stops the third picture.
    broken = _painter(state, [_Painting(fail="request")], cap=2)
    with pytest.raises(EveError):
        asyncio.run(broken.draw("Con chó", actor="trung"))
    assert broken.used_today() == 1
    asyncio.run(painter.draw("Con gà", actor="trung"))
    with pytest.raises(ImageLimitError):
        asyncio.run(painter.draw("Con vịt", actor="trung"))
    events = [e for e in state.audit.recent(limit=50) if e.action == "image.generate"]
    assert {e.outcome for e in events} == {"success", "failure"}
    assert all("Con" not in json.dumps(e.details or {}) for e in events)  # never the prompt (K3)


def test_drawing_needs_chatgpt_and_refuses_a_bad_picture(state: AppState) -> None:
    with pytest.raises(NoPainterError):
        asyncio.run(_painter(state, []).draw("x", actor="t"))
    with pytest.raises(EveError):
        asyncio.run(_painter(state, [_Painting(picture="bm90IGEgcG5n")]).draw("x", actor="t"))


def test_the_body_and_the_stream_like_the_sample() -> None:
    body = build_body("mèo", "1024x1024", "high", [ImagePart("image/png", PNG_1PX)], "gpt-x")
    assert body["tool_choice"]["mode"] == "required"
    assert body["input"][0]["content"][1]["type"] == "input_image"
    event = {
        "type": "response.completed",
        "response": {"output": [{"type": "image_generation_call", "result": "QUJD"}]},
    }
    assert image_b64(event) == "QUJD"
    assert image_b64({"type": "x", "partial_image_b64": "UA=="}) == "UA=="


def test_the_tool_shows_the_picture_under_the_answer(state: AppState, owner_secret: str) -> None:
    painter = _painter(state, [_Painting()])
    tool = image_tool(painter, state.chat.image_file)
    job = ToolContext(actor="job:1", user_id=None, conversation_id="job:1")
    out = asyncio.run(tool.handler({"prompt": "Con mèo", "references": ["a" * 16]}, job))
    assert out == "Reference pictures are only available in a chat with the user."
    # Scheduled work draws too (bảng 5D, D6): the answer names the file in the Brain.
    out = asyncio.run(tool.handler({"prompt": "Con mèo"}, job))
    assert isinstance(out, Receipt)
    assert "saved in the Brain as attachments/" in out.text
    assert painter.used_today() == 1
    ctx = ToolContext(actor="trung", user_id=_user(state), conversation_id="c" * 32)
    out = asyncio.run(tool.handler({"prompt": "Con mèo", "references": ["nope"]}, ctx))
    assert out == "Picture 'nope' is not in this chat."
    out = asyncio.run(tool.handler({"prompt": "Con mèo"}, ctx))
    assert isinstance(out, Receipt)
    assert out.label == "Đã tạo ảnh"
    assert out.images[0]["kind"] == "image"


def test_the_button_draws_into_a_chat(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    settings = client.get("/api/images/settings").json()
    assert settings["settings"]["daily_max"] == 30
    put = client.put(
        "/api/images/settings", json={"daily_max": 5, "quality": "low"}, headers=headers
    )
    assert put.status_code == 200
    assert put.json()["settings"]["daily_max"] == 5
    card = _Painting()
    state.painter.registry = _Registry([card])
    ref = _upload(client, headers, "mau.jpg", _photo(300, 200)).json()
    done = client.post(
        "/api/images/generate",
        json={"prompt": "Vẽ lại theo phong cách tranh màu nước", "references": [ref["id"]]},
        headers=headers,
    )
    assert done.status_code == 201, done.text
    conv = done.json()["conversation_id"]
    assert card.bodies[0]["tools"][0]["quality"] == "low"
    assert card.bodies[0]["input"][0]["content"][1]["type"] == "input_image"
    rows = state.chat.messages(_user(state), conv)
    assert rows[0].meta
    assert rows[0].meta["attachments"][0]["kind"] == "image"
    assert not state.chat._is_untrusted(conv)  # the owner's pictures (bảng 5D, D3)
    picture = (rows[1].meta or {})["images"][0]
    shown = client.get(f"/api/chat/conversations/{conv}/images/{picture['id']}")
    assert shown.status_code == 200
    assert shown.content.startswith(b"\x89PNG")
    other = client.post(
        "/api/images/generate", json={"prompt": "x", "conversation_id": "nope"}, headers=headers
    )
    assert other.status_code == 404


def test_each_chat_keeps_its_own_copy_and_a_failed_question_leaves_none(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    item = _upload(client, headers, "anh.jpg", _photo(400, 300)).json()
    provider = SeeingProvider(chunks=["Ừ."])
    state.chat.registry.override("fake", lambda: provider)
    user_id = _user(state)
    first = reply(state, user_id, "Ảnh này?", provider="fake", attachments=[item["id"]])
    second = reply(state, user_id, "Lại ảnh này?", provider="fake", attachments=[item["id"]])
    a, b = first[-1]["conversation_id"], second[-1]["conversation_id"]
    path_a = state.chat.messages(user_id, a)[0].meta["attachments"][0]["path"]  # type: ignore[index]
    path_b = state.chat.messages(user_id, b)[0].meta["attachments"][0]["path"]  # type: ignore[index]
    assert path_a != path_b
    state.chat.delete(user_id, b, actor="trung")
    assert not (state.brain.root / path_b).exists()
    assert client.get(f"/api/chat/conversations/{a}/images/{item['id']}").status_code == 200

    # A question that is not stored (here: a chat that does not exist) leaves no copy.
    folder = state.brain.root / "attachments"
    before = sorted(p.name for p in folder.rglob("*.jpg"))
    with pytest.raises(EveError):
        reply(
            state,
            user_id,
            "Ảnh?",
            provider="fake",
            attachments=[item["id"]],
            conversation_id="f" * 32,
        )
    assert sorted(p.name for p in folder.rglob("*.jpg")) == before


# -- cleaning old pictures (bảng giữ/bỏ 5D, D1 = like ma_nguon-mau) -----------------------------


def test_old_pictures_go_first_and_notes_images_stay(tmp_path: Path) -> None:
    month = tmp_path / "attachments" / "2026-11"
    month.mkdir(parents=True)
    now = 1_800_000_000.0
    for name, age_days, size in (
        ("a" * 16, 40, 10),
        ("b" * 16, 5, 600_000),
        ("c" * 16, 1, 600_000),
    ):
        path = month / f"{name}.png"
        path.write_bytes(b"x" * size)
        os.utime(path, (now - age_days * 86400, now - age_days * 86400))
    note_image = tmp_path / "attachments" / "so-do-mang.png"  # a note's own image: knowledge
    note_image.write_bytes(b"x" * 10)
    os.utime(note_image, (now - 400 * 86400, now - 400 * 86400))

    keep = {"all": True}
    sweeper = PictureSweeper(tmp_path, max_age_days=30, max_mb=1, keep_all=lambda: keep["all"])
    assert sweeper.sweep(now) == 0  # GitHub sync keeps pictures: nothing is cleaned
    keep["all"] = False
    assert sweeper.sweep(now) == 2  # too old, then the oldest until 1 MB fits
    assert sorted(p.name for p in month.iterdir()) == [f"{'c' * 16}.png"]
    assert note_image.exists()
    assert sweeper.maybe() == 0  # at most every six hours
    assert plan([("x", 1, now)], now, 0, 0) == []  # 0 turns both rules off


def test_a_cleaned_picture_is_said_to_the_model(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    item = _upload(client, headers, "anh.jpg", _photo(400, 300)).json()
    provider = SeeingProvider(chunks=["Ừ."])
    state.chat.registry.override("fake", lambda: provider)
    user_id = _user(state)
    events = reply(state, user_id, "Ảnh này?", provider="fake", attachments=[item["id"]])
    conv = events[-1]["conversation_id"]
    row = state.chat.messages(user_id, conv)[0]
    (state.brain.root / row.meta["attachments"][0]["path"]).unlink()  # type: ignore[index]
    again = {"conversation_id": conv, "replace_from": row.id, "attachments": [item["id"]]}
    reply(state, user_id, "Ảnh này?", provider="fake", **again)
    asked = provider.requests[-1].messages[-1]
    assert not asked.images
    assert "đã được dọn" in asked.content
    assert client.get(f"/api/chat/conversations/{conv}/images/{item['id']}").status_code == 404


# -- borrowed eyes (bảng giữ/bỏ 5D, D2 = like ma_nguon-mau) ------------------------------------


def test_a_card_without_eyes_gets_a_description_from_another_card(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    item = _upload(client, headers, "hoa-don.jpg", _photo(400, 300)).json()
    blind = FakeProvider(chunks=["Tổng là 120.000đ."])
    eyes = SeeingProvider(chunks=["Hoá đơn, tổng cộng 120.000đ, mã HD-77."], name="chatgpt")
    state.chat.registry.override("fake", lambda: blind)
    state.chat.registry.override("chatgpt", lambda: eyes)
    user_id = _user(state)
    events = reply(state, user_id, "Tổng bao nhiêu?", provider="fake", attachments=[item["id"]])
    assert events[-1]["type"] == "done"
    looked = eyes.requests[0].messages[0]
    assert len(looked.images) == 1  # the other card saw the picture
    assert "Tổng bao nhiêu?" in looked.content
    asked = blind.requests[0].messages[-1]
    assert not asked.images
    assert "thẻ chatgpt đã xem hộ" in asked.content
    assert "<mo_ta_anh>\nHoá đơn, tổng cộng 120.000đ, mã HD-77.\n</mo_ta_anh>" in asked.content

    # Asked again: the description is remembered, the other card is not asked twice.
    again = {"conversation_id": events[-1]["conversation_id"], "attachments": [item["id"]]}
    row = state.chat.messages(user_id, again["conversation_id"])[0]
    reply(state, user_id, "Tổng bao nhiêu?", provider="fake", replace_from=row.id, **again)
    assert len(eyes.requests) == 1
    assert "HD-77" in blind.requests[-1].messages[-1].content


def test_without_other_eyes_the_card_says_it_cannot_see(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    item = _upload(client, headers, "anh.jpg", _photo(400, 300)).json()
    blind = FakeProvider(chunks=["Tôi không xem được ảnh."])
    state.chat.registry.override("fake", lambda: blind)
    reply(state, _user(state), "Ảnh gì?", provider="fake", attachments=[item["id"]])
    assert "không xem được ảnh" in blind.requests[0].messages[-1].content
