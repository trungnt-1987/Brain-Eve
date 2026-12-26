# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Eve's own user guide: found before a turn and offered as ``eve_help`` (v0.1.0)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from eve.chatbots.runtime import NEVER
from eve.help.docs import GUIDE_DIR, MAX_FILE_CHARS, HelpDocs, parse
from eve.help.tool import before_turn, items_of, tool
from eve.mcp.types import Mode, ToolContext
from eve.providers.base import ToolCall
from eve.state import AppState
from tests.fakes import FakeProvider
from tests.test_chat import owner_id, reply

__all__ = ["owner_id"]

INSTALL = """# Cài đặt Eve

Cách đưa Eve lên máy của bạn.

## Cài đặt

### Cài Eve như thế nào?
Từ khoá: cài đặt, cài, install, một lệnh, máy chủ
Chạy tệp eve-cai-dat.sh bằng quyền quản trị, chọn mạng nội bộ hoặc chỉ máy này.

### Làm sao cập nhật Eve?
Từ khoá: cập nhật, nâng cấp, update, phiên bản
Vào Cài đặt, mục Cập nhật, bấm Cập nhật ngay.
"""

CHANNELS = """# Kênh chat

Zalo, Telegram và Messenger.

## Zalo

### Bật Zalo cá nhân
Từ khoá: zalo, zalo cá nhân, đăng nhập QR
Mở trang Chatbot, chọn Zalo cá nhân và quét mã QR bằng điện thoại.

### Messenger làm chatbot khách được chưa?
Từ khoá: messenger, chatbot khách, facebook
Chưa. Chatbot khách hiện chỉ chạy trên Telegram và Zalo cá nhân.
"""

MODELS = """# Chọn phương án

Giúp chọn Model.

### Tôi nên dùng Model nào?
Từ khoá: chọn model, model nào, nên dùng, tư vấn
Hỏi ngược người dùng: ngân sách, có chạy trên máy riêng không, dữ liệu có nhạy cảm không.
"""

RULES = """# Quy tắc trả lời

Luôn trả lời ngắn, theo từng bước, và không đoán.

### Quy tắc
Từ khoá: quy tắc
Chỉ dùng thông tin có trong hướng dẫn.
"""


@pytest.fixture
def guide(tmp_path: Path) -> HelpDocs:
    for name, text in {
        "03-cai-dat.md": INSTALL,
        "07-kenh-chat.md": CHANNELS,
        "18-tu-van.md": MODELS,
        "22-quy-tac-tra-loi.md": RULES,
        "README.md": "# not a guide file\n\n### Cài đặt\nTừ khoá: cài đặt",
    }.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    return HelpDocs(tmp_path)


def test_a_file_is_cut_into_its_question_blocks() -> None:
    title, passages = parse("03-cai-dat.md", INSTALL)
    assert title == "Cài đặt Eve"
    assert [p.id for p in passages] == ["03-cai-dat#1", "03-cai-dat#2"]
    assert passages[0].heading == "Cài Eve như thế nào?"
    # The "## group" line of the next group is not part of an answer.
    text = "# T\n\n## A\n\n### Q1\nTừ khoá: a\nx\n\n## B\n\n### Q2\nTừ khoá: b\ny"
    _, grouped = parse("01-a.md", text)
    assert [p.text for p in grouped] == ["### Q1\nTừ khoá: a\nx", "### Q2\nTừ khoá: b\ny"]


def test_a_long_block_is_cut_at_line_breaks() -> None:
    body = "\n".join(f"Dòng {i} " + "x" * 90 for i in range(60))
    _, passages = parse("05-dai.md", f"# Dài\n\n### Câu hỏi\nTừ khoá: dài\n{body}")
    assert len(passages) > 1
    assert passages[1].id == "05-dai#1.2"
    assert all(len(p.text) <= 1600 for p in passages)


def test_only_numbered_guide_files_are_read(guide: HelpDocs) -> None:
    assert [name for name, _ in guide.files()] == [
        "03-cai-dat.md",
        "07-kenh-chat.md",
        "18-tu-van.md",
        "22-quy-tac-tra-loi.md",
    ]
    assert guide.read("README") is None
    assert guide.read("../x") is None


@pytest.mark.parametrize(
    ("question", "file"),
    [
        ("Cài Eve như thế nào?", "03-cai-dat.md"),
        ("cai dat eve the nao", "03-cai-dat.md"),  # no accents
        ("Làm sao cập nhật?", "03-cai-dat.md"),
        ("Bật Zalo cá nhân?", "07-kenh-chat.md"),
        ("bat zalo ca nhan", "07-kenh-chat.md"),
        ("Messenger làm chatbot khách được chưa?", "07-kenh-chat.md"),
        ("Tôi nên dùng Model nào?", "18-tu-van.md"),
    ],
)
def test_questions_find_their_file_first(guide: HelpDocs, question: str, file: str) -> None:
    found = guide.search(question)
    assert found, question
    assert found[0].file == file


@pytest.mark.parametrize("question", ["Hôm nay trời đẹp quá", "viết thơ về mùa thu", "Eve", ""])
def test_unrelated_questions_find_nothing(guide: HelpDocs, question: str) -> None:
    assert guide.search(question) == []


def test_the_turn_block_carries_rules_passages_and_the_never_guess_lines(guide: HelpDocs) -> None:
    used = before_turn(guide, "Bật Zalo cá nhân?", tools=True)
    assert used is not None
    assert "luôn ưu tiên khối này" in used.text
    assert "Tài liệu hướng dẫn chưa có thông tin này" in used.text
    assert "quét mã QR" in used.text
    assert "Luôn trả lời ngắn" in used.text  # the rules file, first
    assert "eve_help" in used.text  # a Model with tools is told to look too
    assert used.items[0]["file"] == "07-kenh-chat.md"
    assert used.items[0]["title"] == "Kênh chat"
    assert used.items[0]["headings"][0] == "Bật Zalo cá nhân"
    assert "eve_help" not in (before_turn(guide, "Bật Zalo cá nhân?") or used).text
    assert before_turn(guide, "Hôm nay trời đẹp quá") is None


def test_a_short_follow_up_is_read_with_the_question_before(guide: HelpDocs) -> None:
    assert before_turn(guide, "còn gì nữa?") is None
    used = before_turn(guide, "còn QR?", ("Bật Zalo cá nhân thế nào",))
    assert used is not None
    assert used.items[0]["file"] == "07-kenh-chat.md"


def test_the_tool_searches_reads_and_lists(guide: HelpDocs) -> None:
    run = tool(guide)
    ctx: Any = ToolContext

    async def call(**args: Any) -> str:
        return str(await run.handler(args, ctx))

    found = asyncio.run(call(op="search", query="cập nhật eve"))
    assert "Cập nhật ngay" in found
    assert "chưa có thông tin" not in found
    none = asyncio.run(call(op="search", query="thơ mùa thu"))
    assert "guide has no information" in none
    whole = asyncio.run(call(op="read", id="03-cai-dat"))
    assert "Cài Eve như thế nào?" in whole
    assert "Cập nhật ngay" in asyncio.run(call(op="read", id="03-cai-dat#2"))
    assert "No such guide file" in asyncio.run(call(op="read", id="../../etc/passwd"))
    assert "07-kenh-chat.md · Kênh chat" in asyncio.run(call(op="list"))
    assert items_of([]) == []


def test_the_guide_reaches_the_prompt_of_every_chat_turn(
    state: AppState, owner_id: int, guide: HelpDocs
) -> None:
    assert state.chat.guide is not None
    state.chat.guide.folder = guide.folder
    provider = FakeProvider(chunks=["Quét mã QR nhé."])
    state.chat.registry.override("fake", lambda: provider)
    events = reply(state, owner_id, "Bật Zalo cá nhân thế nào?", provider="fake")
    system = str(provider.requests[0].system)
    assert "Hướng dẫn chính thức của Eve" in system
    assert "quét mã QR bằng điện thoại" in system
    assert "eve_help" in system  # the Model has tools here
    helped = next(e for e in events if e["type"] == "help")
    assert helped["items"][0]["title"] == "Kênh chat"
    done = events[-1]
    stored = state.chat.messages(owner_id, done["conversation_id"])[-1]
    assert stored.meta is not None
    assert stored.meta["help"][0]["file"] == "07-kenh-chat.md"
    # A question that is not about Eve gets no block and no guide event.
    other = FakeProvider()
    state.chat.registry.override("other", lambda: other)
    events = reply(state, owner_id, "Hôm nay trời đẹp quá", provider="other")
    assert "Hướng dẫn chính thức" not in str(other.requests[0].system)
    assert not [e for e in events if e["type"] == "help"]
    # Without tools the block still comes, and the tool line does not.
    plain = FakeProvider()
    state.chat.registry.override("plain", lambda: plain)
    reply(state, owner_id, "Cài Eve như thế nào?", provider="plain", tool_mode=Mode.OFF)
    text = str(plain.requests[0].system)
    assert "Hướng dẫn chính thức của Eve" in text
    assert "eve_help" not in text


def test_the_model_may_also_look_things_up_itself(
    state: AppState, owner_id: int, guide: HelpDocs
) -> None:
    assert state.chat.guide is not None
    state.chat.guide.folder = guide.folder
    provider = FakeProvider(
        chunks=["Đang tra. "], tool=ToolCall("h1", "eve_help", {"op": "read", "id": "03-cai-dat"})
    )
    state.chat.registry.override("fake", lambda: provider)
    events = reply(state, owner_id, "hãy mở trọn hướng dẫn", provider="fake")
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["status"] == "ok"
    assert "eve-cai-dat.sh" in str(provider.requests[1].messages[-1].content)


def test_switching_the_tool_off_stops_the_lookup_too(
    state: AppState, owner_id: int, guide: HelpDocs
) -> None:
    assert state.chat.guide is not None
    state.chat.guide.folder = guide.folder
    state.tooling.hub.configure("eve_help", enabled=False, actor="t")
    provider = FakeProvider()
    state.chat.registry.override("fake", lambda: provider)
    reply(state, owner_id, "Bật Zalo cá nhân thế nào?", provider="fake")
    assert "Hướng dẫn chính thức" not in str(provider.requests[0].system)
    assert "eve_help" not in {t.name for t in provider.requests[0].tools}


def test_the_guide_is_not_part_of_the_brain_or_the_customer_bots(state: AppState) -> None:
    assert "eve_help" in NEVER
    root = state.brain.root.resolve()
    assert not GUIDE_DIR.resolve().is_relative_to(root)
    assert not root.is_relative_to(GUIDE_DIR.resolve())
    # Nothing of it is a note, a source or a searchable page of the Brain.
    for note in state.brain.list_notes() if hasattr(state.brain, "list_notes") else []:
        assert "tai-lieu" not in str(note)


def test_the_shipped_files_are_small_and_well_formed() -> None:
    for path in sorted(GUIDE_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        assert len(text) < MAX_FILE_CHARS, path.name
        assert text.lstrip().startswith("# "), path.name


#: (question, the file that must be among the passages found). The six checks of the owner.
SHIPPED_QUESTIONS = [
    ("Cài Eve như thế nào?", "03-cai-dat-eve"),
    ("Làm sao cập nhật?", "04-cap-nhat-va-quay-lai"),
    ("Bật Zalo cá nhân?", "15-kenh-nhan-tin"),
    ("Tôi nên dùng Model nào?", "18-tu-van-chon-phuong-an"),
    ("Sao lưu Google Drive cần gì?", "16-sao-luu-khoi-phuc-dong-bo"),
    ("Messenger làm chatbot khách được chưa?", "14-chatbot-tra-loi-khach"),
    ("Kết nối Google Workspace thế nào?", "23-ket-noi-google-workspace"),
    ("Cách kết nối Gmail với Eve?", "23-ket-noi-google-workspace"),
    ("Lỗi redirect_uri_mismatch là gì?", "23-ket-noi-google-workspace"),
    ("Kết nối Fanpage Facebook thế nào?", "24-ket-noi-meta-facebook-instagram-threads"),
    ("Chatbot có trả lời bình luận không?", "24-ket-noi-meta-facebook-instagram-threads"),
    ("Kết nối Instagram thế nào?", "24-ket-noi-meta-facebook-instagram-threads"),
    ("Kết nối Threads với Eve?", "24-ket-noi-meta-facebook-instagram-threads"),
    ("Ghi âm cuộc họp thế nào?", "25-cuoc-hop-ghi-am-bien-ban"),
    ("Gửi biên bản họp qua Zalo?", "25-cuoc-hop-ghi-am-bien-ban"),
    # The words that start a request are not what it asks about (QA2-01).
    ("Hướng dẫn tạo quy trình", "12-cong-su-quy-trinh-auto"),
    ("Tôi muốn Eve nhắc việc mỗi sáng thì làm sao?", "09-nhiem-vu-nhac-hen-thong-bao-webhook"),
    ("Muốn xoá cuộc trò chuyện thì làm thế nào", "07-tro-chuyen-cung-eve"),
    ("Dùng Eve trên điện thoại thế nào?", "05-truy-cap-tu-xa-https-dien-thoai"),
    ("quên mật khẩu thì sao", "17-bao-mat-va-quyen-rieng-tu"),
]


def test_the_shipped_guide_is_complete() -> None:
    docs = HelpDocs()
    assert docs.available()
    names = [n for n, _ in docs.files()]
    assert [n[:2] for n in names] == [f"{i:02d}" for i in range(26)]
    assert docs.rules()


@pytest.mark.parametrize(("question", "file"), SHIPPED_QUESTIONS)
def test_the_shipped_guide_answers_the_owners_questions(question: str, file: str) -> None:
    used = before_turn(HelpDocs(), question)
    assert used is not None, question
    found = {item["file"].removesuffix(".md") for item in used.items}
    assert file in found, (question, sorted(found))


@pytest.mark.parametrize(
    "hello", ["Xin chào Eve", "Chào Eve, hôm nay thế nào?", "Cảm ơn nhé", "hi eve"]
)
def test_a_greeting_brings_no_guide_block(hello: str) -> None:
    assert HelpDocs().search(hello) == []


@pytest.mark.parametrize(
    "everyday",
    [
        "Tóm tắt giúp anh",
        "tra",
        "viết email xin nghỉ phép",
        "tạo ảnh con mèo",
        "giá vàng hôm nay",
        # QA2-01: three or four passages came with each of these.
        "Xin chào Eve, đây là tin thử số 1",
        "Chào Eve. Trả lời đúng một câu ngắn: thủ đô của Việt Nam là gì?",
        "Xin chào Eve, tin đã sửa",
        "Hôm nay tôi nên làm việc gì trước?",
        "Eve ơi 1 cộng 1 bằng mấy",
        "Tôi nên ăn gì tối nay?",
        "Hello Eve, this is a test",
        "Sửa lại câu trên",
        "Eve",
    ],
)
def test_an_everyday_request_brings_no_guide_block(everyday: str) -> None:
    assert before_turn(HelpDocs(), everyday) is None


def test_every_answer_of_the_guide_is_still_found_by_its_question() -> None:
    docs = HelpDocs()
    lost = [
        p.heading
        for p in docs._load()[0]
        if p.file not in {f.file for f in docs.search(p.heading, strict=True)}
    ]
    assert lost == []


@pytest.mark.parametrize("question", ["Eve là gì?", "giới thiệu về Eve One", "Tell me about Eve"])
def test_asking_what_eve_is_gets_the_introduction(question: str) -> None:
    found = HelpDocs().search(question, strict=True)
    assert "Eve là gì và dùng để làm gì?" in {p.heading for p in found}


@pytest.mark.parametrize(
    "question",
    [
        "Eve làm được những gì?",
        "Eve làm được gì?",
        "Eve có thể làm gì cho tôi?",
        "Chào Eve, Eve làm được những việc gì?",
        "Eve ơi, Eve giúp được gì cho mình?",
        "bạn làm được những gì",
        "eve lam duoc gi",
        "Hi Eve, what can you do?",
        "What can Eve do for me?",
        "What are Eve\u2019s main features?",
    ],
)
def test_asking_what_eve_can_do_gets_the_list_of_functions(question: str) -> None:
    """RQA2-04: often the very first question; it got nothing since the guide became strict."""
    for recent in ((), ("Eve là gì?",)):  # also right after another question
        used = before_turn(HelpDocs(), question, recent)
        assert used is not None
        assert "Eve có những chức năng chính nào?" in used.text


@pytest.mark.parametrize(
    "question",
    [
        "Hi Eve, what is the capital of France?",
        "Eve ơi, HTML là gì?",
        "Eve ơi, làm gì khi bị sốt?",
        "Eve làm được gì với bó hoa héo?",
        "Tôi có thể làm gì cho mẹ?",
        "Eve ơi, tôi có thể làm gì?",
        "Eve giới thiệu sách hay",
        "What can I do for my mother?",
        "Eve có khoẻ không?",
    ],
)
def test_a_general_question_to_eve_brings_no_guide_block(question: str) -> None:
    assert before_turn(HelpDocs(), question) is None


def test_exactly_the_26_guide_files_ship_with_the_package() -> None:
    """The files are package data (the Docker image installs the package, not the source tree)."""
    import tomllib

    names = sorted(p.name for p in GUIDE_DIR.glob("*.md"))
    assert len(names) == 26
    assert [n[:2] for n in names] == [f"{i:02d}" for i in range(26)]
    assert {p.name for p in GUIDE_DIR.iterdir()} <= {*names, ".gitkeep"}
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    config = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    build = config["tool"]["hatch"]["build"]
    included = build.get("artifacts", []) + build["targets"]["wheel"].get("artifacts", [])
    assert "eve/help/tai-lieu/*.md" in included


def test_no_route_serves_the_guide_files(client: Any, owner_secret: str) -> None:
    """Only Eve's chat reads them: no module with routes touches them, and no URL returns them."""
    from tests.conftest import login

    root = Path(__file__).resolve().parents[1] / "eve"
    for path in sorted(root.rglob("*.py")):
        if "help" in path.parts or path.name == "state.py" or path.parent.name == "chat":
            continue
        text = path.read_text(encoding="utf-8")
        assert "GUIDE_DIR" not in text, path
        assert "tai-lieu" not in text, path
    for path in sorted(root.rglob("routes.py")):
        assert "HelpDocs" not in path.read_text(encoding="utf-8"), path
    login(client, owner_secret)
    first = sorted(GUIDE_DIR.glob("*.md"))[0].name
    for url in (
        f"/tai-lieu/{first}",
        f"/api/help/{first}",
        f"/api/tai-lieu/{first}",
        f"/static/{first}",
        f"/{first}",
        "/api/help",
    ):
        response = client.get(url)
        assert response.status_code in (404, 405), (url, response.status_code)
        assert "Hướng dẫn" not in response.text[:200], url
