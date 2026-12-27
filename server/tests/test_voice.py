# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Voice (v0.0.3 Đợt 5, 5E): speech to text, FPT.AI and Piper, settings and the API."""

from __future__ import annotations

import asyncio
import functools
import json
import os
import stat
import sys
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.providers.base import Completion, Usage
from eve.providers.chatgpt_auth import ChatGPTTokens
from eve.state import AppState
from eve.voice.ears import (
    GROQ_URL,
    OPENAI_URL,
    TRANSCRIBE_URL,
    AudioRejectedError,
    Ears,
    VoiceUnavailableError,
    audio_kind,
    clean_heard,
)
from eve.voice.mouth import FptVoice, PiperVoice, SpeakError, speakable
from eve.voice.settings import VoiceSettings
from tests.conftest import login


def sync(fn: Callable[..., Coroutine[Any, Any, None]]) -> Callable[..., None]:
    """Run an async test with ``asyncio.run`` (the suite has no async plugin)."""

    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> None:
        asyncio.run(fn(*args, **kwargs))

    return run


AUDIO = b"\x1aE\xdf\xa3fake-webm-recording"
SAID = "Nhắc tôi gọi cho anh Nam lúc 3 giờ chiều"


class FakeModels:
    """Only what :class:`Ears` asks of the Models page."""

    def __init__(
        self, cards: dict[str, dict[str, str]], card_models: dict[str, str] | None = None
    ) -> None:
        self.cards = cards
        self.card_models = card_models or {}

    def usable_keys(self, card: str) -> list[tuple[str | None, float]]:
        return [(account, 0.0) for account in self.cards.get(card, {})]

    def default_for(self, card: str) -> str:
        return self.card_models.get(card, "")

    def credential(self, card: str, account: str | None) -> str | None:
        return self.cards[card][account or ""]

    def token_store(self, card: str, account: str | None) -> None:
        return None


def _ears(models: FakeModels, handler: Any) -> Ears:
    return Ears(
        models,  # type: ignore[arg-type]
        gemini_model="gemini-test",
        openai_model="gpt-4o-mini-transcribe",
        groq_model="whisper-large-v3-turbo",
        transport=httpx.MockTransport(handler),
        clock=lambda: 1_000.0,
    )


# -- speech to text -----------------------------------------------------------------------------


def test_silence_phrases_are_dropped_and_real_words_kept() -> None:
    assert clean_heard("Hãy subscribe cho kênh Ghiền Mì Gõ để không bỏ lỡ") == ""
    assert clean_heard("  Thank you for watching!  ") == ""
    assert clean_heard("...") == ""
    assert clean_heard(SAID) == SAID
    # A long dictation that happens to mention a channel is not silence.
    long = "Hôm nay mình bàn về việc đăng ký kênh bán hàng mới " * 3
    assert clean_heard(long) == long.strip()


def test_only_recording_types_from_the_chat_box_are_taken() -> None:
    assert audio_kind("audio/webm;codecs=opus") == "webm"
    assert audio_kind("audio/mp4") == "m4a"
    for bad in ("video/mp4", "text/plain", "", "application/octet-stream"):
        with pytest.raises(AudioRejectedError):
            audio_kind(bad)


@sync
async def test_cards_are_tried_in_order_and_the_first_answer_wins() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if str(request.url) == TRANSCRIBE_URL:
            return httpx.Response(500, json={"detail": "busy"})
        assert str(request.url) == OPENAI_URL
        assert request.headers["authorization"] == "Bearer sk-openai-1234567890"
        body = request.content
        assert b'name="model"' in body
        assert b"gpt-4o-mini-transcribe" in body
        assert b'name="language"' in body
        assert b"vi" in body
        assert b'filename="recording.webm"' in body
        assert AUDIO in body
        return httpx.Response(200, json={"text": SAID})

    tokens = ChatGPTTokens(access="acc", refresh="ref", account_id="acct", expires=1e12)
    models = FakeModels(
        {
            "chatgpt": {"a1": tokens.dumps()},
            "openai": {"main": "sk-openai-1234567890"},
            "groq": {"main": "gsk-unused"},
        }
    )
    heard = await _ears(models, handler).transcribe(
        AUDIO, "audio/webm;codecs=opus", VoiceSettings()
    )
    assert heard.text == SAID
    assert heard.card == "openai"
    assert seen == [TRANSCRIBE_URL, OPENAI_URL]


@sync
async def test_chatgpt_sign_in_sends_the_account_and_the_recording() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == TRANSCRIBE_URL
        assert request.headers["authorization"] == "Bearer acc"
        assert request.headers["chatgpt-account-id"] == "acct"
        assert AUDIO in request.content
        return httpx.Response(200, json={"text": SAID})

    tokens = ChatGPTTokens(access="acc", refresh="ref", account_id="acct", expires=1e12)
    heard = await _ears(FakeModels({"chatgpt": {"a1": tokens.dumps()}}), handler).transcribe(
        AUDIO, "audio/webm", VoiceSettings()
    )
    assert heard.card == "chatgpt"
    assert heard.text == SAID


@sync
async def test_a_card_turned_off_is_skipped_and_gemini_reads_inline_audio() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "generativelanguage.googleapis.com" in str(request.url)
        assert request.headers["x-goog-api-key"] == "AIza-test-key"
        body = json.loads(request.content)
        part = body["contents"][0]["parts"][1]["inline_data"]
        assert part["mime_type"] == "audio/ogg"
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": SAID}]}}]})

    models = FakeModels({"groq": {"main": "gsk"}, "gemini": {"main": "AIza-test-key"}})
    heard = await _ears(models, handler).transcribe(
        AUDIO, "audio/ogg", VoiceSettings(ears=["gemini"])
    )
    assert heard.card == "gemini"
    assert heard.text == SAID


@sync
async def test_gemini_hears_with_the_model_of_the_card() -> None:
    """QA2-004: the built-in name was always asked, and Google answers 404 for it with a new
    key, so the microphone never worked on a Gemini-only install."""
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path.rsplit("/", 1)[-1])
        if "gemini-of-the-card" in request.url.path:
            return httpx.Response(404, json={"error": {"message": "no longer available"}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": SAID}]}}]})

    picked = FakeModels({"gemini": {"main": "AIza"}}, {"gemini": "gemini-3.5-flash-lite"})
    heard = await _ears(picked, handler).transcribe(
        AUDIO, "audio/ogg", VoiceSettings(ears=["gemini"])
    )
    assert heard.text == SAID
    assert asked == ["gemini-3.5-flash-lite:generateContent"]
    # A card model that is not there for the key: the built-in name is asked next.
    asked.clear()
    gone = FakeModels({"gemini": {"main": "AIza"}}, {"gemini": "gemini-of-the-card"})
    heard = await _ears(gone, handler).transcribe(
        AUDIO, "audio/ogg", VoiceSettings(ears=["gemini"])
    )
    assert heard.text == SAID
    assert asked == ["gemini-of-the-card:generateContent", "gemini-test:generateContent"]


@sync
async def test_groq_uses_its_own_model() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == GROQ_URL
        assert b"whisper-large-v3-turbo" in request.content
        return httpx.Response(200, json={"text": "Thanks for watching!"})

    heard = await _ears(FakeModels({"groq": {"main": "gsk"}}), handler).transcribe(
        AUDIO, "audio/webm", VoiceSettings()
    )
    # Silence "heard" as a sign-off comes back empty.
    assert heard.text == ""
    assert heard.card == "groq"


@sync
async def test_nothing_connected_or_nothing_answering_says_so() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    with pytest.raises(VoiceUnavailableError, match="no speech-to-text card"):
        await _ears(FakeModels({}), handler).transcribe(AUDIO, "audio/webm", VoiceSettings())
    with pytest.raises(VoiceUnavailableError, match="did not answer"):
        await _ears(FakeModels({"openai": {"main": "sk"}}), handler).transcribe(
            AUDIO, "audio/webm", VoiceSettings()
        )
    with pytest.raises(AudioRejectedError):
        await _ears(FakeModels({"openai": {"main": "sk"}}), handler).transcribe(
            b"", "audio/webm", VoiceSettings()
        )


# -- reading aloud ------------------------------------------------------------------------------


def test_speakable_leaves_out_code_links_and_marks() -> None:
    text = (
        "# Kết quả\n\n**Xong** rồi, xem [báo cáo](https://x.vn/a).\n\n```py\nprint(1)\n```\n- Một"
    )
    said = speakable(text)
    assert "print" not in said
    assert "https" not in said
    assert "*" not in said
    assert "#" not in said
    assert "báo cáo" in said
    assert "Xong" in said
    assert "Một" in said


@sync
async def test_fpt_reads_text_and_waits_for_the_mp3() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url}")
        if request.method == "POST":
            assert request.headers["api-key"] == "fpt-key-123456"
            assert request.headers["voice"] == "leminh"
            assert request.headers["speed"] == "-1"
            assert request.content.decode() == "Xin chào"
            return httpx.Response(
                200, json={"async": "https://file01.fpt.ai/text2speech-v5/a.mp3", "error": 0}
            )
        if len(calls) < 4:
            return httpx.Response(404)
        return httpx.Response(200, content=b"ID3mp3-bytes")

    async def no_wait(_: float) -> None:
        return None

    fpt = FptVoice(lambda: "fpt-key-123456", transport=httpx.MockTransport(handler), sleep=no_wait)
    assert await fpt.speak("Xin chào", voice="leminh", speed=-1) == b"ID3mp3-bytes"
    assert len(calls) == 4


@pytest.mark.parametrize(
    "answer",
    [
        {"async": "https://evil.example/a.mp3", "error": 0},
        {"async": "http://file01.fpt.ai/a.mp3", "error": 0},
        {"async": "https://fpt.ai.evil.example/a.mp3", "error": 0},
        {"async": "https://u:p@file01.fpt.ai/a.mp3", "error": 0},
        {"async": "https://[::1].fpt.ai/a.mp3", "error": 0},
        {"error": 1, "message": "out of quota"},
    ],
)
@sync
async def test_fpt_only_fetches_its_own_https_files(answer: dict[str, Any]) -> None:
    fetched: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            fetched.append(str(request.url))
        return httpx.Response(200, json=answer)

    fpt = FptVoice(lambda: "fpt-key-123456", transport=httpx.MockTransport(handler))
    with pytest.raises(SpeakError):
        await fpt.speak("Xin chào", voice="banmai", speed=0)
    assert fetched == []


@sync
async def test_fpt_without_a_key_says_so() -> None:
    with pytest.raises(SpeakError, match=r"FPT\.AI key"):
        await FptVoice(lambda: None).speak("Xin chào", voice="banmai", speed=0)


def _fake_piper(tmp_path: Path) -> tuple[Path, Path]:
    binary = tmp_path / ("piper.py" if os.name == "nt" else "piper")
    binary.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "if os.environ.get('EVE_MASTER_KEY_FILE') or 'SECRET_FOR_TEST' in os.environ:\n"
        "    sys.exit(3)\n"
        "args = sys.argv[1:]\n"
        "out = args[args.index('--output_file') + 1]\n"
        "text = sys.stdin.read()\n"
        "open(out, 'wb').write(b'RIFF' + text.encode())\n"
    )
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
    voices = tmp_path / "voices"
    voices.mkdir()
    (voices / "vi_VN-test-medium.onnx").write_bytes(b"onnx")
    (voices / "vi_VN-test-medium.onnx.json").write_text("{}")
    # A model without its settings file is not offered.
    (voices / "half.onnx").write_bytes(b"onnx")
    return binary, voices


@sync
async def test_piper_lists_whole_voices_and_reads_locally(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Eve's own environment never reaches Piper (the fake one exits 3 if it sees it).
    monkeypatch.setenv("SECRET_FOR_TEST", "x")
    binary, voices = _fake_piper(tmp_path)
    piper = PiperVoice(binary, voices)
    assert piper.voices() == ["vi_VN-test-medium"]
    audio = await piper.speak("Xin chào", voice="", rate=1.0)
    assert audio.startswith(b"RIFF")
    assert "Xin chào".encode() in audio
    assert list(tmp_path.glob("eve-piper-*")) == []
    assert PiperVoice(tmp_path / "missing", voices).voices() == []
    with pytest.raises(SpeakError, match="not installed"):
        await PiperVoice(tmp_path / "missing", voices).speak("x", voice="", rate=1.0)


# -- settings and API ---------------------------------------------------------------------------


def test_settings_keep_known_values_only() -> None:
    assert VoiceSettings(ears=["gemini", "chatgpt"]).ears == ["chatgpt", "gemini"]
    for bad in ({"ears": ["edge"]}, {"fpt_voice": "nobody"}, {"piper_voice": "../x"}):
        with pytest.raises(ValueError, match=r"voice|card|file name"):
            VoiceSettings(**bad)


def test_voice_api_settings_key_and_errors(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    csrf = {"X-CSRF-Token": login(client, owner_secret)}
    got = client.get("/api/voice").json()
    assert got["settings"]["reader"] == "browser"
    assert got["settings"]["language"] == "vi"
    assert got["ears"] == []
    assert got["fpt_key"] is False
    assert got["max_seconds"] == 300

    changed = client.put(
        "/api/voice/settings",
        json={**got["settings"], "reader": "fpt", "fpt_voice": "lannhi", "tidy": True},
        headers=csrf,
    )
    assert changed.status_code == 200, changed.text
    key = client.put("/api/voice/fpt-key", json={"value": "abcdEFGH12345678"}, headers=csrf)
    assert key.json()["fpt_key"] is True
    assert key.json()["fpt_hint"] == "5678"
    again = client.get("/api/voice").json()
    assert again["settings"]["fpt_voice"] == "lannhi"
    assert again["settings"]["tidy"] is True
    assert "abcdEFGH" not in json.dumps(again)

    # Removing the key moves reading aloud back to the browser.
    cleared = client.delete("/api/voice/fpt-key", headers=csrf).json()
    assert cleared["fpt_key"] is False
    assert cleared["settings"]["reader"] == "browser"
    said = client.post("/api/voice/speak", json={"text": "Xin chào"}, headers=csrf)
    assert said.status_code == 409
    assert said.json()["error"]["code"] == "speak_failed"

    none = client.post(
        "/api/voice/transcribe", content=AUDIO, headers={**csrf, "Content-Type": "audio/webm"}
    )
    assert none.status_code == 409
    assert none.json()["error"]["code"] == "voice_unavailable"
    wrong = client.post(
        "/api/voice/transcribe", content=AUDIO, headers={**csrf, "Content-Type": "video/mp4"}
    )
    assert wrong.status_code == 400
    big = client.post(
        "/api/voice/transcribe",
        content=b"x" * (25 * 1024 * 1024 + 1),
        headers={**csrf, "Content-Type": "audio/webm"},
    )
    assert big.status_code == 413
    # Without the CSRF header a recording is refused before anything else.
    assert client.post("/api/voice/transcribe", content=AUDIO).status_code == 403


def test_transcribe_through_the_api_keeps_words_out_of_the_audit_log(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    state.secrets.set("models.openai.api_key", "sk-openai-1234567890")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"text": SAID})

    state.core.voice.ears._transport = httpx.MockTransport(handler)
    csrf = {"X-CSRF-Token": login(client, owner_secret)}
    assert client.get("/api/voice").json()["ears"] == ["openai"]
    got = client.post(
        "/api/voice/transcribe", content=AUDIO, headers={**csrf, "Content-Type": "audio/webm"}
    )
    assert got.status_code == 200, got.text
    assert got.json() == {"text": SAID, "card": "openai"}
    events = [e for e in state.core.audit.recent(50) if e.action.startswith("voice.")]
    assert [e.action for e in events] == ["voice.transcribe"]
    dumped = json.dumps([e.__dict__ for e in events], default=str)
    assert "Nam" not in dumped
    assert "fake-webm" not in dumped


@sync
async def test_tidy_fixes_punctuation_but_keeps_the_words_when_the_model_rambles(
    state: AppState,
) -> None:
    class Registry:
        def __init__(self, answer: str) -> None:
            self.answer = answer
            self.prompts: list[str] = []

        def background(self, tier: str) -> list[object]:
            return [object()]

        async def complete(
            self, request: Any, steps: Any, _: Any = None
        ) -> tuple[Completion, object]:
            self.prompts.append(request.messages[0].content)
            usage = Usage(input_tokens=1, output_tokens=1)
            return Completion(self.answer, (), "end_turn", usage, "m"), steps[0]

    voice = state.core.voice
    raw = "nhắc tôi gọi cho anh nam lúc 3 giờ chiều"
    fixed, ok = await voice._tidy(raw, Registry(SAID + "."))  # type: ignore[arg-type]
    assert ok
    assert fixed == SAID + "."
    ramble = Registry("Dạ vâng, em sẽ nhắc anh. " * 10)
    kept, ok = await voice._tidy(raw, ramble)  # type: ignore[arg-type]
    assert not ok
    assert kept == raw
    assert ramble.prompts[0].startswith("<voice>")


@sync
async def test_cancelling_a_reading_stops_piper(tmp_path: Path) -> None:
    binary = tmp_path / ("piper.py" if os.name == "nt" else "piper")
    marker = tmp_path / "still-running"
    binary.write_text(
        f"#!{sys.executable}\n"
        "import sys, time\n"
        "sys.stdin.read()\n"
        "time.sleep(3)\n"
        f"open({str(marker)!r}, 'w').write('x')\n"
    )
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
    (tmp_path / "v").mkdir()
    _, voices = _fake_piper(tmp_path / "v")
    piper = PiperVoice(binary, voices)
    task = asyncio.create_task(piper.speak("Xin chào", voice="", rate=1.0))
    await asyncio.sleep(0.5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not piper._one.locked()
    await asyncio.sleep(3.5)
    assert not marker.exists()


@sync
async def test_fpt_gives_up_at_one_deadline() -> None:
    now = [0.0]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"async": "https://file01.fpt.ai/a.mp3", "error": 0})
        now[0] += 15.0  # each poll "takes" 15 s
        return httpx.Response(404)

    async def no_wait(_: float) -> None:
        return None

    fpt = FptVoice(
        lambda: "fpt-key-123456",
        transport=httpx.MockTransport(handler),
        sleep=no_wait,
        clock=lambda: now[0],
    )
    with pytest.raises(SpeakError, match="too long"):
        await fpt.speak("Xin chào", voice="banmai", speed=0)
    assert now[0] <= 60.0


@sync
async def test_a_broken_gemini_answer_moves_on_instead_of_failing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"candidates": ["not-a-dict"]})

    heard = await _ears(FakeModels({"gemini": {"main": "AIza"}}), handler).transcribe(
        AUDIO, "audio/ogg", VoiceSettings(ears=["gemini"])
    )
    assert heard.text == ""

    def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=["list"])

    empty = await _ears(FakeModels({"gemini": {"main": "AIza"}}), broken).transcribe(
        AUDIO, "audio/ogg", VoiceSettings(ears=["gemini"])
    )
    assert empty.text == ""


def test_the_rate_limit_comes_before_the_recording_is_read(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    csrf = {"X-CSRF-Token": login(client, owner_secret)}
    voice = state.core.voice
    for _ in range(voice.limiter.limit):
        voice.check_rate(1, "transcribe")
    read: list[int] = []

    def body() -> Any:
        read.append(1)
        yield AUDIO

    refused = client.post(
        "/api/voice/transcribe", content=body(), headers={**csrf, "Content-Type": "audio/webm"}
    )
    assert refused.status_code == 429
    assert read == []
    # Reading aloud has its own budget: the microphone limit does not stop it.
    voice.check_rate(1, "speak")
