# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Meetings, part 4 (v0.1.30): the minutes, their files, their note and sending them."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import subprocess
import sys
import uuid
import zipfile
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from email import message_from_bytes, policy
from email.errors import MessageError
from typing import Any
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import select, update

from eve.channels.base import ChannelSendError
from eve.channels.zalo_personal import ZaloAccountError
from eve.core.errors import ConflictError, EveError
from eve.gworkspace import service as gworkspace
from eve.gworkspace.service import Account, GoogleWorkspace, _Stored
from eve.jobs.models import KanbanCard
from eve.mcp.types import ToolError
from eve.meetings.carriers import GmailCarrier, ZaloCarrier
from eve.meetings.members import InvalidMemberError, ZaloFriend
from eve.meetings.models import (
    Meeting,
    MeetingAttendee,
    MeetingDelivery,
    MeetingMailing,
    MeetingMember,
    MeetingNote,
    MeetingStep,
    MeetingTask,
)
from eve.meetings.paper import Duty, Info, Minutes, blocks, markdown, plain
from eve.meetings.paper_files import NoFontError, to_docx, to_pdf
from eve.meetings.post import InvalidSendError, Post, PostError, ZaloAccount, letter
from eve.meetings.service import InvalidMeetingError, MeetingService
from eve.projects.models import ProjectDocument
from eve.projects.scope import PROJECTS_DIR
from eve.security.secrets import SecretStore
from eve.state import AppState
from tests.conftest import login
from tests.test_projects import new_project

API = "/api/meetings"
MEMBERS = "/api/meeting-members"
#: A Wednesday, nine in the evening in Vietnam.
HELD = datetime(2026, 12, 23, 14, 0, tzinfo=UTC)
MINH = {"account": "a1b2c3d4e5f6", "id": "1234567890", "name": "Minh IT"}


@pytest.fixture
def meetings(state: AppState) -> MeetingService:
    return state.meetings


@pytest.fixture
def api(client: TestClient, state: AppState, owner_secret: str) -> TestClient:
    for step in ("read", "send"):  # nothing runs in the background
        setattr(state.core.meetings, step, AsyncMock(return_value=False))
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


def person(service: MeetingService, name: str, *, zalo: bool = False, email: bool = False) -> str:
    view = service.members.create(
        name=name, role="Kỹ thuật", email=f"{uuid.uuid4().hex[:8]}@example.com" if email else "",
        project_ids=[], zalo=ZaloFriend(**MINH) if zalo else None, actor="trung",
    )  # fmt: skip
    return view.id


def meeting(
    service: MeetingService, *people: str, project: str | None = None, approved: bool = True,
    held: datetime = HELD, **more: Any,
) -> str:  # fmt: skip
    """A meeting with a draft, approved unless told otherwise."""
    mid = uuid.uuid4().hex
    with service._db.session() as session:
        row = Meeting(
            id=mid, title="Họp tuần: hạ tầng", source="record", status="draft",
            project_id=project, consent_at=held, consent_by="trung", duration_ms=42 * 60_000,
            started_at=held, ended_at=held + timedelta(minutes=42),
        )  # fmt: skip
        for key, value in more.items():
            setattr(row, key, value)
        session.add(row)
        session.flush()
        names = {m.id: m for m in service.members.all()}
        session.add_all(
            MeetingAttendee(meeting_id=mid, member_id=p, name=names[p].name, role=names[p].role)
            for p in people
        )
        session.add_all(
            MeetingNote(meeting_id=mid, kind=kind, position=0, text=text)
            for kind, text in (
                ("summary", "Nhóm rà soát lịch bảo trì."),
                ("decision", "Bảo trì tối thứ bảy."),
                ("open", "Chưa rõ ngân sách."),
            )
        )
        session.add(
            MeetingTask(
                meeting_id=mid, position=0, text="Kiểm tra bản sao lưu", due="2026-12-25",
                member_id=people[0] if people else None, chosen=bool(people),
                name=names[people[0]].name if people else "",
            )
        )  # fmt: skip
        session.add(MeetingTask(meeting_id=mid, position=1, text="Việc nhỏ", chosen=False))
    if approved:
        service.reviews.approve(mid, actor="trung")
    return mid


def change(service: MeetingService, mid: str, **values: Any) -> None:
    with service._db.session() as session:
        session.execute(update(Meeting).where(Meeting.id == mid).values(**values))


# -- the paper ---------------------------------------------------------------------------------


def sample(**more: Any) -> Minutes:
    values: dict[str, Any] = {
        "title": "Họp tuần <b>& hạ tầng</b>",
        "start": datetime(2026, 12, 23, 21, 0),
        "end": datetime(2026, 12, 23, 21, 42),
        "people": ["Minh (Trưởng nhóm)", "Hùng"],
        "summary": ["Nhóm rà soát lịch bảo trì 😀."],
        "decisions": ["Bảo trì tối thứ bảy."],
        "open": [],
        "duties": [Duty("Kiểm tra bản sao lưu", "Hùng", date(2026, 12, 25)), Duty("Gọi", "", None)],
        "info": Info(org="Công ty Mẫu", place="Phòng 2"),
        "number": "BB-2026-12-23-01",
    }
    return Minutes(**{**values, **more})


def pdf_text(data: bytes) -> str:
    text = " ".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)
    return " ".join(text.split())


def docx_text(data: bytes) -> str:
    doc = Document(io.BytesIO(data))
    cells = [c.text for t in doc.tables for row in t.rows for c in row.cells]
    section = doc.sections[0]
    heads = [p.text for h in (section.footer, section.first_page_footer) for p in h.paragraphs]
    return " ".join(" ".join([*heads, *(p.text for p in doc.paragraphs), *cells]).split())


@pytest.mark.parametrize("template", ["business", "official"])
def test_both_templates_say_the_same_in_every_format(template: Any) -> None:
    minutes = sample()
    word = docx_text(to_docx(minutes, template, HELD))
    try:
        pdf = pdf_text(to_pdf(minutes, template))
    except NoFontError:
        pytest.skip("Liberation Serif is not installed")
    for text in (word, pdf):
        for part in (
            "Minh (Trưởng nhóm)", "Bảo trì tối thứ bảy", "Kiểm tra bản sao lưu", "25/12/2026",
            "Phòng 2", "Chưa phân công", "Cuộc họp có ghi âm", "<b>& hạ tầng</b>",
        ):  # fmt: skip
            assert part in text, part
        assert "Bản nháp" not in text
    shown = json.dumps([b.__dict__ for b in blocks(minutes, template)], ensure_ascii=False)
    if template == "business":
        assert "BB-2026-12-23-01" in shown
    else:
        assert "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM" in shown
        assert "BB-2026-12-23-01" not in shown  # an office gives its own number


def test_a_draft_says_so_on_the_paper() -> None:
    minutes = sample(approved=False)
    assert "Bản nháp, chưa được duyệt" in docx_text(to_docx(minutes, "business", HELD))
    try:
        assert "Bản nháp, chưa được duyệt" in pdf_text(to_pdf(minutes, "business"))
    except NoFontError:
        pytest.skip("Liberation Serif is not installed")


def test_the_word_file_carries_no_name_of_a_machine_or_program() -> None:
    data = to_docx(sample(), "business", HELD)
    with zipfile.ZipFile(io.BytesIO(data)) as pack:
        core = pack.read("docProps/core.xml").decode()
    assert "python-docx" not in core


def test_a_line_of_the_meeting_is_no_markup_of_the_note() -> None:
    text = markdown(sample(summary=["# Tiêu đề giả", "[bấm](https://xau.example)", "a | b"]))
    assert "\n# Tiêu đề giả" not in text
    assert "[bấm]" not in text


def test_links_written_in_other_ways_are_no_links_either() -> None:
    text = plain("[[ghi-chu]] ![[ảnh]] &#104;ttp://xau.example www&#46;xau.example AT&T")
    assert "[[" not in text.replace("\\", "")
    assert "\\&#104;ttp" in text
    assert "www\\&#46;" in text
    assert text.endswith("AT&T")
    # The page joins an address again that a sign cut in two.
    text = plain("www.|@xau.example/x https://|xau.example")
    assert not re.search(r"www\.|https?://", text)


def test_a_number_or_a_hash_stays_what_was_said() -> None:
    assert plain("2027. Kế hoạch") == "2027\\. Kế hoạch"
    assert plain("1) Mua cáp") == "1\\) Mua cáp"
    assert plain("Họp C#") == "Họp C\\#"
    assert plain("3.5 triệu, phòng 2)") == "3.5 triệu, phòng 2)"


# -- what the owner fills in -------------------------------------------------------------------


def test_the_minutes_of_a_draft_follow_the_draft(meetings: MeetingService) -> None:
    hung = person(meetings, "Hùng")
    mid = meeting(meetings, hung, approved=False)
    view = meetings.minutes.view(mid)
    text = json.dumps([b.__dict__ for b in view.blocks], ensure_ascii=False)
    assert "Kiểm tra bản sao lưu" in text
    assert "Việc nhỏ" not in text  # it was not chosen
    assert "21:00 đến 21:42 ngày 23/12/2026" in text  # the owner's own time
    assert view.template == "business"
    assert view.auto == "BB-2026-12-23-01"
    assert view.note is None


def test_no_minutes_before_there_is_a_draft(meetings: MeetingService) -> None:
    mid = meeting(meetings, approved=False, status="voices")
    with pytest.raises(ConflictError):
        meetings.minutes.view(mid)


def test_filling_in_and_the_company_of_the_last_time(api: TestClient, state: AppState) -> None:
    service = state.meetings
    first = meeting(service, held=HELD - timedelta(days=7))
    changed = api.patch(
        f"{API}/{first}/minutes",
        json={"org": "  Công ty\nMẫu ", "chair": "Minh", "template": "official"},
    )
    assert changed.status_code == 200
    assert changed.json()["info"]["org"] == "Công ty Mẫu"
    assert changed.json()["template"] == "official"
    second = meeting(service)
    info = api.get(f"{API}/{second}/minutes").json()
    assert info["info"]["org"] == "Công ty Mẫu"
    assert info["info"]["chair"] == ""  # another meeting, another chair
    assert info["template"] == "business"
    # A company that was taken out on purpose does not come back.
    api.patch(f"{API}/{second}/minutes", json={"org": ""})
    assert api.get(f"{API}/{second}/minutes").json()["info"]["org"] == ""


def test_the_company_of_a_project_stays_in_it(api: TestClient, meetings: MeetingService) -> None:
    project = new_project(api)["id"]
    inside = meeting(meetings, project=project)
    meetings.minutes.fill(inside, {"org": "Khách hàng A"}, actor="trung")
    assert meetings.minutes.view(meeting(meetings)).info.org == ""
    other = new_project(api, name="Dự án khác")["id"]
    assert meetings.minutes.view(meeting(meetings, project=other)).info.org == ""
    assert meetings.minutes.view(meeting(meetings, project=project)).info.org == "Khách hàng A"


def test_minutes_that_were_approved_keep_their_company(meetings: MeetingService) -> None:
    without = meeting(meetings, held=HELD - timedelta(days=7))
    before = meeting(meetings, held=HELD - timedelta(days=6), approved=False)
    meetings.minutes.fill(before, {"org": "Công ty A", "unit": "Phòng 1"}, actor="trung")
    taken = meeting(meetings)  # approved with what the meeting before it had
    meetings.minutes.fill(before, {"org": "Công ty B"}, actor="trung")
    assert meetings.minutes.view(without).info.org == ""
    info = meetings.minutes.view(taken).info
    assert (info.org, info.unit) == ("Công ty A", "Phòng 1")


def test_a_company_taken_over_stays_behind_when_the_meeting_moves(
    api: TestClient, meetings: MeetingService
) -> None:
    ours, theirs = (new_project(api, name=name)["id"] for name in ("Dự án X", "Dự án Y"))
    first = meeting(meetings, project=ours, held=HELD - timedelta(days=7))
    meetings.minutes.fill(first, {"org": "Công ty X"}, actor="trung")
    moved = meeting(meetings, project=ours)
    # The one it came from may be gone: the place still knows its company.
    meetings.trash(first, actor="trung")
    meetings.purge(first, actor="trung")
    assert meetings.minutes.view(meeting(meetings, project=ours)).info.org == "Công ty X"
    meetings.update(moved, project_id=theirs, move=True, actor="trung")
    assert meetings.minutes.view(moved).info.org == "Công ty X"  # as it was approved
    assert meetings.minutes.view(meeting(meetings, project=theirs)).info.org == ""


def test_saving_the_box_does_not_make_a_company_ones_own(
    api: TestClient, meetings: MeetingService
) -> None:
    ours, theirs = (new_project(api, name=name)["id"] for name in ("Dự án X", "Dự án Y"))
    first = meeting(meetings, project=ours, held=HELD - timedelta(days=7))
    meetings.minutes.fill(first, {"org": "Công ty X", "unit": "Phòng 1"}, actor="trung")
    for approved in (False, True):
        moved = meeting(meetings, project=ours, approved=approved)
        whole = {**asdict(meetings.minutes.view(moved).info), "chair": "Lan"}
        view = meetings.minutes.fill(moved, whole, actor="trung")
        assert (view.info.org, view.info.chair) == ("Công ty X", "Lan")
        meetings.update(moved, project_id=theirs, move=True, actor="trung")
        assert meetings.minutes.view(meeting(meetings, project=theirs)).info.org == ""
    # Only one of the two changed: this meeting shows both, the next ones there take that one.
    own = meetings.minutes.fill(moved, {"org": "Công ty Y"}, actor="trung").info
    assert (own.org, own.unit) == ("Công ty Y", "Phòng 1")
    info = meetings.minutes.view(meeting(meetings, project=theirs)).info
    assert (info.org, info.unit) == ("Công ty Y", "")
    meetings.minutes.fill(moved, {"unit": "Phòng 9"}, actor="trung")
    info = meetings.minutes.view(meeting(meetings, project=theirs)).info
    assert (info.org, info.unit) == ("Công ty Y", "Phòng 9")
    assert meetings.minutes.view(meeting(meetings, project=ours)).info.org == "Công ty X"


def test_the_minutes_follow_the_board_when_asked(
    api: TestClient, state: AppState, meetings: MeetingService
) -> None:
    minh, lan = person(meetings, "Minh"), person(meetings, "Lan")
    mid = meeting(meetings, minh)
    url = f"{API}/{mid}/minutes"

    def duties() -> list[tuple[str, str]]:
        return [(d.who, str(d.due)) for d in meetings.minutes.read(mid)[0].duties]

    assert api.get(url).json()["board"] == 0
    with state.db.session() as session:
        card = session.scalars(select(KanbanCard)).one()
        card.member_id, card.member_name = lan, "Lan"
        card.due_at = datetime(2027, 3, 31, tzinfo=UTC)
    assert api.get(url).json()["board"] == 1
    assert duties() == [("Minh", "2026-12-25")]  # until then the paper says what was approved
    assert api.post(f"{url}/board").json()["board"] == 0
    assert duties() == [("Lan", "2027-03-31")]
    # The board keeps what is pasted into a title; the paper and the next import do not.
    with state.db.session() as session:
        card = session.scalars(select(KanbanCard)).one()
        card.title, card.due_all_day = "Gọi\x02 thợ\x1b", False
        card.due_at = datetime(9000, 12, 31, 20, tzinfo=UTC)
    assert api.post(f"{url}/board").json()["board"] == 0
    assert duties() == [("Lan", "None")]
    assert api.get(f"{url}/file?format=docx").status_code == 200
    # Minutes of v0.1.30 kept a joined emoji as its parts: nobody changed the task.
    with state.db.session() as session:
        session.scalars(select(KanbanCard)).one().title = "Gọi \U0001f469\u200d\U0001f4bb"
        given = select(MeetingTask).where(MeetingTask.card_id.is_not(None))
        session.scalars(given).one().text = "Gọi \U0001f469\U0001f4bb"
    assert api.get(url).json()["board"] == 0
    with state.db.session() as session:
        session.delete(session.scalars(select(KanbanCard)).one())
    assert api.get(url).json()["board"] == 1
    assert api.post(f"{url}/board").json()["board"] == 0
    assert duties() == []
    assert meetings.get(mid).given == 0


def test_two_people_of_one_name_are_told_apart(meetings: MeetingService) -> None:
    one = meetings.members.create(
        name="Minh", role="Kỹ thuật", email="", project_ids=[], actor="t"
    ).id
    two = meetings.members.create(name="Minh", role="Kho", email="", project_ids=[], actor="t").id
    mid = meeting(meetings, one)
    assert [d.who for d in meetings.minutes.read(mid)[0].duties] == ["Minh"]
    both = meeting(meetings, one, two)
    assert [d.who for d in meetings.minutes.read(both)[0].duties] == ["Minh (Kỹ thuật)"]


def test_the_number_is_fixed_by_the_approval(meetings: MeetingService) -> None:
    first, second = meeting(meetings), meeting(meetings)
    assert meetings.minutes.view(first).auto == "BB-2026-12-23-01"
    assert meetings.minutes.view(second).auto == "BB-2026-12-23-02"
    meetings.trash(first, actor="trung")
    assert meetings.minutes.view(second).auto == "BB-2026-12-23-02"
    assert meetings.minutes.view(meeting(meetings)).auto == "BB-2026-12-23-03"


def test_a_number_is_never_given_twice(meetings: MeetingService) -> None:
    first = meeting(meetings)
    meetings.update(first, started_at=HELD - timedelta(days=8), actor="trung")
    assert meetings.minutes.view(first).auto == "BB-2026-12-23-01"  # it is on paper already
    assert meetings.minutes.view(meeting(meetings)).auto == "BB-2026-12-23-02"


def test_the_pdf_says_what_it_cannot_show(meetings: MeetingService) -> None:
    mid = meeting(meetings, person(meetings, "Lan 😀"))
    assert meetings.minutes.view(mid).pdf_gaps is True
    assert "Lan ?" in pdf_text(to_pdf(*meetings.minutes.read(mid)))
    mid = meeting(meetings, person(meetings, "Lê “An” - 5 %"))
    assert meetings.minutes.view(mid).pdf_gaps is False
    mid = meeting(meetings, person(meetings, "Cat\u20116 5\u202f%"))
    assert meetings.minutes.view(mid).pdf_gaps is False
    assert "Cat-6 5 %" in pdf_text(to_pdf(*meetings.minutes.read(mid)))
    mid = meeting(meetings, person(meetings, "田中 Kenta"))
    assert meetings.minutes.view(mid).pdf_gaps is True
    minutes, template = meetings.minutes.read(mid)
    assert "?? Kenta" in pdf_text(to_pdf(minutes, template))
    assert "田中 Kenta" in docx_text(to_docx(minutes, template, HELD))
    # One emoji of two parts: nothing drawn for what joins them.
    minutes, template = meetings.minutes.read(
        meeting(meetings, person(meetings, "\U0001f469\u200d\U0001f4bb Mai"))
    )
    assert "?? Mai" in pdf_text(to_pdf(minutes, template))
    assert "\U0001f469\u200d\U0001f4bb Mai" in docx_text(to_docx(minutes, template, HELD))


def test_what_word_cannot_hold_never_gets_in(meetings: MeetingService) -> None:
    bad = chr(0xFFFE) + chr(0xFFFF)
    mid = meeting(meetings, person(meetings, f"Lan{bad}"), approved=False)
    meetings.update(mid, title=f"Họp{bad} tuần", actor="trung")
    meetings.reviews.set_notes(mid, "summary", [f"Tóm{bad} tắt"], actor="trung")
    minutes, template = meetings.minutes.read(mid)
    assert "Tóm tắt" in docx_text(to_docx(minutes, template, HELD))


def test_two_pages_save_one_note(api: TestClient, state: AppState) -> None:
    mid = meeting(state.meetings)
    with ThreadPoolExecutor(4) as pool:
        for done in [
            pool.submit(state.meetings.minutes.save_note, mid, actor="trung") for _ in range(4)
        ]:
            done.result()
    assert len(list((state.brain.root / "notes/cuoc-hop").glob("*.md"))) == 1


def test_people_of_an_old_meeting_keep_the_role_they_had(meetings: MeetingService) -> None:
    lan, minh = person(meetings, "Lan"), person(meetings, "Minh")
    mid = meeting(meetings, minh, lan)
    meetings.members.update(
        minh, name="Minh Trần", role="Giám đốc", email=None, project_ids=None, actor="trung"
    )
    hoa = person(meetings, "Hoa")
    view = meetings.update(mid, title="Tên mới", member_ids=[lan, minh, hoa], actor="trung")
    assert [(a.name, a.role) for a in view.attendees] == [
        ("Minh", "Kỹ thuật"),
        ("Lan", "Kỹ thuật"),
        ("Hoa", "Kỹ thuật"),
    ]


def test_an_address_that_cannot_be_opened_hides_nobody(
    api: TestClient, meetings: MeetingService
) -> None:
    lan = person(meetings, "Lan", email=True)
    person(meetings, "Minh", email=True)
    with meetings._db.session() as session:
        session.get_one(MeetingMember, lan).contact_enc = "of-another-key"
    found = {m["name"]: bool(m["email"]) for m in api.get(MEMBERS).json()}
    assert found == {"Lan": False, "Minh": True}


def test_a_paper_that_cannot_be_written_was_not_sent(
    meetings: MeetingService, monkeypatch: pytest.MonkeyPatch
) -> None:
    meetings.post.zalo = Zalo()
    lan = person(meetings, "Lan", zalo=True)
    mid = meeting(meetings, lan)
    by_zalo(meetings, mid, lan)
    monkeypatch.setattr("eve.meetings.paper_files.to_docx", Mock(side_effect=ValueError("bad")))
    work(meetings)
    assert states(meetings) == [("Lan", "zalo", "failed", "error")]


def test_files_over_the_api(api: TestClient, meetings: MeetingService) -> None:
    mid = meeting(meetings)
    word = api.get(f"{API}/{mid}/minutes/file?format=docx")
    assert word.status_code == 200
    assert "Bien-ban-hop-2026-12-23.docx" in word.headers["content-disposition"]
    assert "Bảo trì tối thứ bảy" in docx_text(word.content)
    pdf = api.get(f"{API}/{mid}/minutes/file?format=pdf&template=official")
    if pdf.status_code == 503:
        assert pdf.json()["error"]["code"] == "no_font"
    else:
        assert pdf.content.startswith(b"%PDF")
    assert api.get(f"{API}/{mid}/minutes/file?format=exe").status_code == 422
    del api.headers["X-CSRF-Token"]
    api.cookies.clear()
    assert api.get(f"{API}/{mid}/minutes/file?format=docx").status_code == 401


# -- when the meeting was ----------------------------------------------------------------------


def test_the_time_of_an_uploaded_meeting(api: TestClient, meetings: MeetingService) -> None:
    body = {
        "title": "Họp cũ", "consent": True,
        "upload": {"name": "hop.mp3", "size": 10, "held_at": "2026-12-01T09:00:00+07:00"},
    }  # fmt: skip
    made = api.post(API, json=body)
    assert made.status_code == 201
    assert made.json()["started_at"].startswith("2026-12-01T02:00:00")
    for wrong in ("1970-01-01T00:00:00Z", "2999-01-01T00:00:00Z", "2026-12-01T09:00:00"):
        body["upload"]["held_at"] = wrong  # type: ignore[index]
        assert api.post(API, json=body).status_code == 422, wrong


def test_changing_the_day_of_a_meeting(meetings: MeetingService) -> None:
    mid = meeting(meetings, approved=False)
    assert not meetings.reviews.view(mid).stale
    meetings.update(mid, started_at=HELD + timedelta(hours=2), actor="trung")
    view = meetings.get(mid)
    assert view.ended_at == HELD + timedelta(hours=2, minutes=42)
    assert not meetings.reviews.view(mid).stale  # still the same day in Vietnam
    meetings.update(mid, started_at=HELD + timedelta(hours=4), actor="trung")
    assert meetings.reviews.view(mid).stale
    with pytest.raises(InvalidMeetingError):
        meetings.update(mid, started_at=datetime(1999, 1, 1, tzinfo=UTC), actor="trung")


def test_answers_that_knew_another_day_are_forgotten(meetings: MeetingService) -> None:
    mid = meeting(meetings, approved=False, status="text")
    with meetings._db.session() as session:
        session.add(MeetingStep(meeting_id=mid, kind="tasks", first=0, end=1, state="done"))
    meetings.update(mid, started_at=HELD - timedelta(days=3), actor="trung")
    with meetings._db.session() as session:
        assert session.scalar(select(MeetingStep.id)) is None


# -- the note ----------------------------------------------------------------------------------


def listed(service: MeetingService) -> dict[str, str]:
    """Note documents of the projects: project -> path."""
    with service._db.session() as session:
        rows = session.scalars(select(ProjectDocument).where(ProjectDocument.kind == "note"))
        return {r.project_id: r.note_path or "" for r in rows}


def test_a_note_of_the_common_place(api: TestClient, state: AppState) -> None:
    mid = meeting(state.meetings)
    saved = api.post(f"{API}/{mid}/minutes/note", json={})
    assert saved.status_code == 200, saved.text
    note = saved.json()["note"]
    assert note == {
        "path": "notes/cuoc-hop/2026-12-23-hop-tuan-ha-tang.md", "changed": False, "stale": False,
    }  # fmt: skip
    written = state.brain.read(note["path"])
    assert "Bảo trì tối thứ bảy" in written.body
    assert written.frontmatter["untrusted"] is True  # what a room said is not the owner's word
    assert listed(state.meetings) == {}
    # Saving again changes the same note; another meeting of that name gets its own.
    api.patch(f"{API}/{mid}/minutes", json={"place": "Phòng 2"})
    assert api.get(f"{API}/{mid}/minutes").json()["note"]["stale"] is True
    again = api.post(f"{API}/{mid}/minutes/note", json={}).json()["note"]
    assert again == note
    other = meeting(state.meetings)
    path = api.post(f"{API}/{other}/minutes/note", json={}).json()["note"]["path"]
    assert path == "notes/cuoc-hop/2026-12-23-hop-tuan-ha-tang-2.md"


def test_only_approved_minutes_become_a_note(api: TestClient, meetings: MeetingService) -> None:
    mid = meeting(meetings, approved=False)
    refused = api.post(f"{API}/{mid}/minutes/note", json={})
    assert refused.status_code == 409
    assert refused.json()["error"]["details"]["reason"] == "not_approved"


def test_a_note_the_owner_changed_is_not_lost(api: TestClient, state: AppState) -> None:
    mid = meeting(state.meetings)
    path = api.post(f"{API}/{mid}/minutes/note", json={}).json()["note"]["path"]
    note = state.brain.read(path)
    state.brain.write(path, note.body + "\nGhi thêm.\n", note.frontmatter, actor="trung")
    refused = api.post(f"{API}/{mid}/minutes/note", json={})
    assert refused.status_code == 409
    assert refused.json()["error"]["details"]["reason"] == "note_changed"
    assert "Ghi thêm" in state.brain.read(path).body
    assert api.post(f"{API}/{mid}/minutes/note", json={"overwrite": True}).status_code == 200
    assert "Ghi thêm" not in state.brain.read(path).body


def test_the_note_goes_where_the_meeting_goes(api: TestClient, state: AppState) -> None:
    service = state.meetings
    one = new_project(api)
    two = new_project(api, name="Dự án khác")
    mid = meeting(service, project=one["id"])
    first = service.minutes.save_note(mid, actor="trung").note
    assert first is not None
    assert first.path.startswith(f"{PROJECTS_DIR}/")
    assert listed(service) == {one["id"]: first.path}
    # Changed by the owner, then moved: the words stay.
    note = state.brain.read(first.path)
    state.brain.write(first.path, note.body + "\nGhi thêm.\n", note.frontmatter, actor="trung")
    service.update(mid, project_id=two["id"], move=True, actor="trung")
    assert not state.brain.exists(first.path)
    moved = service.minutes.view(mid).note
    assert moved is not None
    assert moved.changed
    assert "Ghi thêm" in state.brain.read(moved.path).body
    assert listed(service) == {two["id"]: moved.path}
    # In the trash no chat reads it; it comes back as it was.
    service.trash(mid, actor="trung")
    assert not state.brain.exists(moved.path)
    assert listed(service) == {}
    service.restore(mid, actor="trung")
    back = service.minutes.view(mid).note
    assert back == moved
    assert "Ghi thêm" in state.brain.read(moved.path).body
    assert listed(service) == {two["id"]: moved.path}
    # To the common place: the project does not list it any more.
    service.update(mid, project_id=None, move=True, actor="trung")
    common = service.minutes.view(mid).note
    assert common is not None
    assert common.path.startswith("notes/cuoc-hop/")
    assert listed(service) == {}


def test_a_note_that_was_removed_by_hand(state: AppState) -> None:
    service = state.meetings
    mid = meeting(service)
    saved = service.minutes.save_note(mid, actor="trung").note
    assert saved is not None
    state.brain.apply({saved.path: None}, message="test")
    assert service.minutes.view(mid).note is None
    service.trash(mid, actor="trung")
    service.restore(mid, actor="trung")
    assert service.minutes.view(mid).note is None
    assert service.minutes.save_note(mid, actor="trung").note == saved


# -- people on Zalo ----------------------------------------------------------------------------


def test_the_zalo_of_a_member(api: TestClient, state: AppState) -> None:
    made = api.post(MEMBERS, json={"name": "Minh", "zalo": MINH}).json()
    assert made["zalo"] == MINH
    mid = made["id"]
    with state.meetings._db.session() as session:
        kept = session.get_one(MeetingMember, mid).contact_enc
        assert kept is not None
        assert MINH["id"] not in kept
    changed = api.patch(f"{MEMBERS}/{mid}", json={"email": "minh@example.com"}).json()
    assert changed["zalo"] == MINH
    gone = api.patch(f"{MEMBERS}/{mid}", json={"zalo": None}).json()
    assert gone["zalo"] is None
    assert gone["email"] == "minh@example.com"
    wrong = {**MINH, "id": "không phải số"}
    assert api.post(MEMBERS, json={"name": "Hùng", "zalo": wrong}).status_code == 422
    with pytest.raises(InvalidMemberError):
        state.meetings.members.create(
            name="Hùng", role="", email="", project_ids=[], zalo=ZaloFriend("x", "1", ""), actor="t"
        )


class Zalo:
    """The owner's Zalo. ``answers`` are used up one by one: an error, or None for "sent"."""

    def __init__(self, *answers: Exception | None) -> None:
        self.answers = list(answers)
        self.sent: list[tuple[str, str, bytes, str]] = []

    async def accounts(self) -> list[ZaloAccount]:
        return [ZaloAccount(MINH["account"], "Zalo công việc", True)]

    async def friends(self, account_id: str, query: str) -> list[ZaloFriend]:
        return [ZaloFriend(**MINH)] if query.lower() in "minh it" else []

    async def send(self, friend: ZaloFriend, name: str, data: bytes, text: str) -> None:
        answer = self.answers.pop(0) if self.answers else None
        if answer is not None:
            raise answer
        self.sent.append((friend.id, name, data, text))


class Mail:
    """The owner's Gmail."""

    def __init__(self, *answers: Exception | None) -> None:
        self.answers = list(answers)
        self.sent: list[tuple[str, bytes]] = []

    def accounts(self) -> list[str]:
        return ["owner@example.com"]

    async def send(self, account: str, message: bytes) -> None:
        answer = self.answers.pop(0) if self.answers else None
        if answer is not None:
            raise answer
        self.sent.append((account, message))


def test_looking_for_someone_on_zalo(api: TestClient, state: AppState) -> None:
    state.meetings.post.zalo = Zalo()
    find = f"{MEMBERS}/zalo"
    found = api.post(find, json={"account": MINH["account"], "query": "minh"}).json()
    assert found["friends"] == [MINH]
    assert found["accounts"][0]["ready"] is True
    assert api.post(find, json={}).json()["friends"] == []
    assert api.post(find, json={"account": "../x"}).status_code == 422
    state.meetings.post.zalo = None
    assert api.post(find, json={}).json() == {"accounts": [], "friends": []}


# -- sending -----------------------------------------------------------------------------------


def ask(
    member_ids: Sequence[str], channels: Sequence[str] = ("zalo", "email"), **more: Any
) -> dict[str, Any]:
    return {
        "key": uuid.uuid4().hex, "subject": "Biên bản họp",
        "to": [{"member_id": one, "channels": list(channels)} for one in member_ids],
        "message": "Gửi mọi người.\nNhờ xem lại.", "sender": "owner@example.com", **more,
    }  # fmt: skip


def by_zalo(service: MeetingService, mid: str, *people: str) -> None:
    body = {**ask([]), "to": {one: ["zalo"] for one in people}}
    service.post.start(mid, **body, template=None, actor="trung")


def work(service: MeetingService) -> int:
    async def go() -> int:
        n = 0
        while await service.post.step():
            n += 1
        return n

    return asyncio.run(go())


def states(service: MeetingService) -> list[tuple[str, str, str, str | None]]:
    with service._db.session() as session:
        rows = session.scalars(select(MeetingDelivery).order_by(MeetingDelivery.id))
        return [(r.name, r.channel, r.state, r.error) for r in rows]


def test_two_pages_that_send_at_once_send_once(api: TestClient, state: AppState) -> None:
    service = state.meetings
    service.post.zalo, service.post.mail = Zalo(), Mail()
    minh = person(service, "Minh", zalo=True)
    mid = meeting(service, minh)
    first = ask(member_ids=[minh], channels=["zalo"], last=0)
    assert api.post(f"{API}/{mid}/send", json=first).status_code == 202
    second = api.post(f"{API}/{mid}/send", json={**first, "key": uuid.uuid4().hex})
    assert second.status_code == 409
    assert second.json()["error"]["details"]["reason"] == "sent_meanwhile"
    assert api.post(f"{API}/{mid}/send", json=first).status_code == 202  # the same press
    newest = api.get(f"{API}/{mid}/send").json()["sent"][-1]["id"]
    known = ask(member_ids=[minh], channels=["zalo"], last=newest)
    assert api.post(f"{API}/{mid}/send", json=known).status_code == 202


def test_sending_by_both_channels(api: TestClient, state: AppState) -> None:
    service = state.meetings
    zalo, mail = Zalo(), Mail()
    service.post.zalo, service.post.mail = zalo, mail
    minh = person(service, "Minh", zalo=True, email=True)
    hung = person(service, "Hùng", email=True)
    lan = person(service, "Lan")
    away = person(service, "Vắng", zalo=True)
    mid = meeting(service, minh, hung, lan)
    seen = api.get(f"{API}/{mid}/send").json()
    assert [(r["name"], r["zalo"], r["email"]) for r in seen["recipients"]] == [
        ("Hùng", False, True), ("Lan", False, False), ("Minh", True, True),
    ]  # fmt: skip
    assert seen["mail"] == ["owner@example.com"]
    body = ask(member_ids=[minh, hung, lan, away])
    assert api.post(f"{API}/{mid}/send", json=body).status_code == 202
    assert api.post(f"{API}/{mid}/send", json=body).status_code == 202  # pressed twice
    assert work(service) == 3
    assert states(service) == [
        ("Hùng", "email", "sent", None), ("Minh", "zalo", "sent", None),
        ("Minh", "email", "sent", None),
    ]  # fmt: skip
    friend, name, data, text = zalo.sent[0]
    assert (friend, name) == (MINH["id"], "Bien-ban-hop-2026-12-23.docx")
    assert "Bảo trì tối thứ bảy" in docx_text(data)
    assert text == "Gửi mọi người.\nNhờ xem lại."
    letter_ = message_from_bytes(mail.sent[0][1], policy=policy.default)
    assert letter_["Subject"] == "Biên bản họp"
    assert letter_["To"].addresses[0].addr_spec.endswith("@example.com")
    attached = next(letter_.iter_attachments())
    assert attached.get_filename() == "Bien-ban-hop-2026-12-23.docx"
    assert [d["state"] for d in api.get(f"{API}/{mid}/send").json()["sent"]] == ["sent"] * 3
    assert api.get("/api/inbox").json() is not None


def test_each_person_has_their_own_ways(api: TestClient, state: AppState) -> None:
    service = state.meetings
    service.post.zalo, service.post.mail = Zalo(), Mail()
    minh = person(service, "Minh", zalo=True, email=True)
    lan = person(service, "Lan", zalo=True, email=True)
    mid = meeting(service, minh, lan)
    to = [
        {"member_id": minh, "channels": ["zalo"]},
        {"member_id": lan, "channels": ["email"]},
    ]
    assert api.post(f"{API}/{mid}/send", json={**ask([]), "to": to}).status_code == 202
    work(service)
    assert [s[:3] for s in states(service)] == [
        ("Lan", "email", "sent"),
        ("Minh", "zalo", "sent"),
    ]


def test_only_the_channel_that_failed_is_sent_again(api: TestClient, state: AppState) -> None:
    service = state.meetings
    zalo, mail = Zalo(PostError("zalo_off")), Mail()
    service.post.zalo, service.post.mail = zalo, mail
    minh = person(service, "Minh", zalo=True, email=True)
    mid = meeting(service, minh)
    told: list[str] = []
    service.post._inbox.add = lambda *a, **_: told.append(a[2])  # type: ignore[method-assign,assignment]
    api.post(f"{API}/{mid}/send", json=ask(member_ids=[minh]))
    work(service)
    assert states(service) == [
        ("Minh", "zalo", "failed", "zalo_off"),
        ("Minh", "email", "sent", None),
    ]
    assert len(told) == 1
    assert "1 tin" in told[0]
    ids = [d["id"] for d in api.get(f"{API}/{mid}/send").json()["sent"]]
    # Both are named, only the one that did not arrive goes out.
    assert api.post(f"{API}/{mid}/send/retry", json={"ids": ids}).status_code == 202
    assert work(service) == 1
    assert [s[2] for s in states(service)] == ["sent", "sent"]
    assert len(zalo.sent) == len(mail.sent) == 1


def test_an_old_page_sends_nothing_again(api: TestClient, state: AppState) -> None:
    service = state.meetings
    zalo = Zalo(PostError("zalo_off"))
    service.post.zalo = zalo
    minh = person(service, "Minh", zalo=True)
    mid = meeting(service, minh)
    by_zalo(service, mid, minh)
    work(service)
    ids = [d["id"] for d in api.get(f"{API}/{mid}/send").json()["sent"]]
    by_zalo(service, mid, minh)  # by the main button of another page
    work(service)
    api.post(f"{API}/{mid}/send/retry", json={"ids": ids})
    assert work(service) == 0
    assert len(zalo.sent) == 1


def test_the_main_button_of_an_old_page_knows_of_the_second_try(
    api: TestClient, state: AppState
) -> None:
    service = state.meetings
    zalo = Zalo(PostError("zalo_off"))
    service.post.zalo = zalo
    minh, lan = person(service, "Minh", zalo=True), person(service, "Lan", zalo=True)
    mid = meeting(service, minh, lan)
    by_zalo(service, mid, minh, lan)
    work(service)
    seen = api.get(f"{API}/{mid}/send").json()["sent"]
    newest = max(d["id"] for d in seen)
    failed = [d["id"] for d in seen if d["state"] == "failed"]
    assert len(failed) == 1
    api.post(f"{API}/{mid}/send/retry", json={"ids": failed})
    work(service)
    assert [s[2] for s in states(service)] == ["sent", "sent"]
    old = ask(member_ids=[minh, lan], channels=["zalo"], last=newest)
    answer = api.post(f"{API}/{mid}/send", json=old)
    assert answer.json()["error"]["details"]["reason"] == "sent_meanwhile"
    assert work(service) == 0
    assert len(zalo.sent) == 2


def test_a_message_nobody_knows_about_is_never_sent_by_itself(meetings: MeetingService) -> None:
    zalo = Zalo(PostError("no_answer", unsure=True), RuntimeError("bug"))
    meetings.post.zalo = zalo
    minh, hung = (person(meetings, n, zalo=True) for n in ("Minh", "Hùng"))
    mid = meeting(meetings, minh, hung)
    by_zalo(meetings, mid, minh, hung)
    assert work(meetings) == 2
    assert [s[2:] for s in states(meetings)] == [("unknown", "no_answer"), ("unknown", "error")]
    assert work(meetings) == 0


def test_a_server_that_stopped_while_sending(meetings: MeetingService, state: AppState) -> None:
    zalo = Zalo()
    meetings.post.zalo = zalo
    minh, hung = (person(meetings, n, zalo=True) for n in ("Minh", "Hùng"))
    mid = meeting(meetings, minh, hung)
    by_zalo(meetings, mid, minh, hung)
    assert meetings.post._pick() is not None  # marked, then the power went
    after = Post(
        state.db, state.audit, state.jobs.inbox, meetings.members, meetings.minutes,
        get=meetings._get,
    )  # fmt: skip
    after.zalo = zalo
    meetings.post = after
    assert work(meetings) == 1
    assert [s[2:] for s in states(meetings)] == [("unknown", "interrupted"), ("sent", None)]
    assert len(unsent(state)) == 1


def unsent(state: AppState) -> list[str]:
    return [i.body for i in state.jobs.inbox.items() if i.title == "Biên bản họp chưa gửi hết"]


def test_letters_that_waited_too_long_ring_the_bell_once(
    meetings: MeetingService, state: AppState
) -> None:
    zalo = Zalo()
    meetings.post.zalo = zalo
    minh, hung = (person(meetings, n, zalo=True) for n in ("Minh", "Hùng"))
    mid = meeting(meetings, minh, hung)
    by_zalo(meetings, mid, minh, hung)
    with meetings._db.session() as session:
        for row in session.scalars(select(MeetingDelivery)):
            row.at -= timedelta(hours=2)
    assert work(meetings) == 0
    assert [s[2:] for s in states(meetings)] == [("failed", "late")] * 2
    [body] = unsent(state)
    assert body.startswith("2 tin")
    assert work(meetings) == 0
    assert len(unsent(state)) == 1


def test_what_waited_too_long_or_lost_its_meeting_is_not_sent(meetings: MeetingService) -> None:
    zalo = Zalo()
    meetings.post.zalo = zalo
    minh = person(meetings, "Minh", zalo=True)
    old, gone = meeting(meetings, minh), meeting(meetings, minh)
    for mid in (old, gone):
        by_zalo(meetings, mid, minh)
    with meetings._db.session() as session:
        first = session.scalars(select(MeetingDelivery).order_by(MeetingDelivery.id)).first()
        assert first is not None
        first.at -= timedelta(hours=2)
    meetings.trash(gone, actor="trung")
    assert work(meetings) == 0
    assert [s[2:] for s in states(meetings)] == [("failed", "late"), ("failed", "stopped")]
    assert zalo.sent == []


def test_a_person_without_an_address_any_more(meetings: MeetingService) -> None:
    meetings.post.zalo = Zalo()
    minh, hung = (person(meetings, n, zalo=True) for n in ("Minh", "Hùng"))
    mid = meeting(meetings, minh, hung)
    by_zalo(meetings, mid, minh, hung)
    meetings.members.delete(minh, actor="trung")
    meetings.members.update(
        hung, name=None, role=None, email=None, project_ids=None, set_zalo=True, actor="trung"
    )
    work(meetings)
    assert {s[3] for s in states(meetings)} == {"no_address"}


@pytest.mark.parametrize(
    ("more", "code"),
    [
        ({"channels": ["email"], "subject": "  "}, 422),
        ({"channels": ["email"], "sender": "other@example.com"}, 409),
        ({"channels": ["sms"]}, 422),
        ({"channels": []}, 422),
        ({"member_ids": []}, 422),
        ({"message": "x" * 2001}, 422),
        ({"key": "abc"}, 422),
    ],
)
def test_refused_requests(
    api: TestClient, state: AppState, more: dict[str, Any], code: int
) -> None:
    service = state.meetings
    service.post.zalo, service.post.mail = Zalo(), Mail()
    minh = person(service, "Minh", zalo=True, email=True)
    mid = meeting(service, minh)
    body = ask(**{"member_ids": [minh], **more})
    assert api.post(f"{API}/{mid}/send", json=body).status_code == code
    assert states(service) == []


def test_a_draft_is_not_sent(api: TestClient, state: AppState) -> None:
    service = state.meetings
    service.post.zalo, service.post.mail = Zalo(), Mail()
    minh = person(service, "Minh", zalo=True)
    mid = meeting(service, minh, approved=False)
    refused = api.post(f"{API}/{mid}/send", json=ask(member_ids=[minh]))
    assert refused.status_code == 409
    assert api.post(f"{API}/{mid}/send/retry", json={"ids": [1]}).status_code == 409
    assert api.post(f"{API}/{mid}/send/retry", json={"ids": [2**63]}).status_code == 422


def test_nobody_to_reach(meetings: MeetingService) -> None:
    meetings.post.mail = Mail()
    lan = person(meetings, "Lan")
    mid = meeting(meetings, lan)
    with pytest.raises(InvalidSendError):
        by_zalo(meetings, mid, lan)


def test_messages_of_another_meeting_are_out_of_reach(meetings: MeetingService) -> None:
    meetings.post.zalo = Zalo(PostError("busy"))
    minh = person(meetings, "Minh", zalo=True)
    one, two = meeting(meetings, minh), meeting(meetings, minh)
    by_zalo(meetings, one, minh)
    work(meetings)
    with meetings._db.session() as session:
        rid = session.scalar(select(MeetingDelivery.id))
    assert rid is not None
    assert meetings.post.again(two, [rid], actor="t") == 0
    assert meetings.post.again(one, [rid], actor="t") == 1


def test_the_audit_has_no_address(meetings: MeetingService, state: AppState) -> None:
    meetings.post.zalo = Zalo()
    minh = person(meetings, "Minh", zalo=True, email=True)
    mid = meeting(meetings, minh)
    by_zalo(meetings, mid, minh)
    rows = [r for r in state.audit.recent(50) if r.action == "meeting.send"]
    assert rows
    assert MINH["id"] not in str(vars(rows[0]))


def test_purging_a_meeting_removes_what_was_sent(meetings: MeetingService) -> None:
    meetings.post.zalo = Zalo()
    minh = person(meetings, "Minh", zalo=True)
    mid = meeting(meetings, minh)
    by_zalo(meetings, mid, minh)
    meetings.purge(mid, actor="t")
    with meetings._db.session() as session:
        assert session.scalar(select(MeetingMailing.id)) is None
        assert session.scalar(select(MeetingDelivery.id)) is None


def test_a_letter_goes_to_one_address_only() -> None:
    raw = letter("a@b.vn", "c@d.vn", "Chào", "Nội dung", "x.docx", b"1")
    assert b"To: c@d.vn" in raw
    for bad in ("c@d.vn, e@f.vn", "c@d.vn\nBcc: e@f.vn", "không phải"):
        with pytest.raises((ValueError, MessageError)):
            letter("a@b.vn", bad, "Chào", "Nội dung", "x.docx", b"1")


# -- the carriers ------------------------------------------------------------------------------


class Channels:
    """What the carrier needs of the channel service."""

    def __init__(self, error: Exception | None = None, state: str = "logged_in") -> None:
        self.error, self.account_state = error, state
        self.available = True
        self.adapters = {"zalo_personal": self}
        self.calls: list[tuple[Any, ...]] = []
        self.accounts_error: Exception | None = None

    def zalo(self) -> Channels:
        return self

    async def zalo_accounts(self) -> list[dict[str, Any]]:
        if self.accounts_error is not None:
            raise self.accounts_error
        return [
            {
                "id": MINH["account"],
                "nickname": "",
                "zalo_name": "Việc",
                "state": self.account_state,
            }
        ]

    async def account_threads(self, account: str, query: str, kind: str) -> list[dict[str, Any]]:
        return [
            {"thread_id": "1", "type": "user", "name": "Minh"},
            {"thread_id": "2", "type": "user", "name": ""},
        ]

    async def account_send_file(self, *args: Any, owner: bool) -> None:
        assert owner
        self.calls.append(args)
        if self.error is not None:
            raise self.error


def carrier(channels: Channels) -> ZaloCarrier:
    return ZaloCarrier(lambda: channels)  # type: ignore[arg-type,return-value]


def test_what_zalo_answers() -> None:
    async def go(channels: Channels) -> tuple[str, bool]:
        try:
            await carrier(channels).send(ZaloFriend(**MINH), "x.docx", b"1", "Chào")
        except PostError as exc:
            return exc.reason, exc.unsure
        return "sent", False

    for error, wanted in (
        (None, ("sent", False)),
        (ZaloAccountError("not_allowed", 403), ("not_friend", False)),
        (ZaloAccountError("retry_later", 429), ("busy", False)),
        (ZaloAccountError("send_failed", 502), ("no_answer", True)),
        (ChannelSendError("no answer"), ("no_answer", True)),
    ):
        assert asyncio.run(go(Channels(error))) == wanted
    down = Channels()
    down.accounts_error = ChannelSendError("down")
    signed_out = Channels(state="logged_out")
    for channels in (down, signed_out):
        assert asyncio.run(go(channels)) == ("zalo_off", False)
        assert channels.calls == []  # nothing left the server


def test_whose_zalo_it_is() -> None:
    channels = Channels()
    assert asyncio.run(carrier(channels).accounts()) == [ZaloAccount(MINH["account"], "Việc", True)]
    assert [f.name for f in asyncio.run(carrier(channels).friends(MINH["account"], ""))] == ["Minh"]
    channels.accounts_error = ZaloAccountError("other_brain", 409)
    assert asyncio.run(carrier(channels).accounts()) == []
    channels.accounts_error = ZaloAccountError("busy", 409)
    with pytest.raises(ZaloAccountError):
        asyncio.run(carrier(channels).accounts())
    channels.available = False
    assert asyncio.run(carrier(channels).accounts()) == []


def google(state: AppState, answer: Any, **account: Any) -> GoogleWorkspace:
    desk = GoogleWorkspace(
        SecretStore(state.db, state.vault, state.audit), state.audit, version="t",
        public_url=lambda: None, transport=httpx.MockTransport(answer),
    )  # fmt: skip
    row = Account(
        email="owner@example.com", services=["gmail"], partial=[], refresh_token="r" * 20,
        connected_at="",
    )  # fmt: skip
    for key, value in account.items():
        setattr(row, key, value)
    desk._save(_Stored("id", "secret", [row]))
    return desk


def test_what_gmail_answers(state: AppState) -> None:
    def go(*answers: Any) -> tuple[str, list[httpx.Request]]:
        seen: list[httpx.Request] = []
        left = list(answers)

        def answer(request: httpx.Request) -> httpx.Response:
            if str(request.url) == gworkspace.TOKEN_URL:
                return httpx.Response(200, json={"access_token": f"t{len(seen)}"})
            seen.append(request)
            now = left.pop(0)
            if isinstance(now, Exception):
                raise now
            return now if isinstance(now, httpx.Response) else httpx.Response(now, json={})

        try:
            asyncio.run(
                GmailCarrier(lambda: google(state, answer)).send("owner@example.com", b"\xff>?")
            )
        except PostError as exc:
            return f"{exc.reason}{'?' if exc.unsure else ''}", seen
        return "sent", seen

    said, seen = go(200)
    assert said == "sent"
    assert str(seen[0].url) == gworkspace.SEND_URL
    assert base64.urlsafe_b64decode(json.loads(seen[0].content)["raw"]) == b"\xff>?"
    assert go(401, 200)[0] == "sent"
    assert go(401, 401)[0] == "mail_off"
    assert go(403)[0] == "mail_api"
    assert go(httpx.Response(403, json={"reason": "rateLimitExceeded"}))[0] == "busy"
    assert go(429)[0] == "busy"
    assert go(400)[0] == "refused"
    assert go(502)[0] == "no_answer?"
    assert go(httpx.ReadTimeout("slow"))[0] == "no_answer?"
    assert go(httpx.ConnectError("no"))[0] == "mail_off"


def test_accounts_that_can_send_mail(state: AppState) -> None:
    def never(_: httpx.Request) -> httpx.Response:
        raise AssertionError

    assert google(state, never).mail_accounts() == ["owner@example.com"]
    assert google(state, never, services=["drive"]).mail_accounts() == []
    out = google(state, never, expired=True)
    assert out.mail_accounts() == []
    with pytest.raises(ToolError):
        asyncio.run(out.send_mail("owner@example.com", ""))


# -- the documents of a project ----------------------------------------------------------------


def test_a_full_project_still_gets_its_note(
    api: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("eve.projects.service.MAX_DOCUMENTS", 0)
    project = new_project(api)["id"]
    mid = meeting(state.meetings, project=project)
    note = state.meetings.minutes.save_note(mid, actor="trung").note
    assert note is not None
    assert state.brain.exists(note.path)
    assert listed(state.meetings) == {}


def test_without_a_brain_there_is_no_note(meetings: MeetingService) -> None:
    mid = meeting(meetings)
    meetings.minutes.brain = None
    with pytest.raises(EveError):
        meetings.minutes.save_note(mid, actor="trung")
    assert meetings.minutes.view(mid).note is None


def test_the_server_starts_without_the_libraries_of_the_files() -> None:
    """DEV1-04: 14 MB and 0.1 s for files most starts never write."""
    code = "import sys, eve.app; print([m for m in ('docx', 'reportlab') if m in sys.modules])"
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert done.stdout.strip().splitlines()[-1] == "[]"
