# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Skills (Kỹ năng, v0.0.3 A8): store, migration, routing, tool and the page's API."""

from __future__ import annotations

import asyncio
import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from eve.brain.store import BrainStore
from eve.mcp.types import Mode, ToolContext
from eve.providers.base import ToolCall
from eve.skills.finder import SkillFinder
from eve.skills.store import InvalidSkillError, SkillStore, check_description, read_import
from eve.skills.tools import SkillTools, render_skill
from eve.state import AppState
from tests.conftest import login

CTX = ToolContext(actor="trung", user_id=1, conversation_id="c1")


@pytest.fixture
def store(tmp_path: Path) -> SkillStore:
    brain = BrainStore(tmp_path / "vault")
    brain.init()
    return SkillStore(brain, tmp_path / "skills-state.json")


def add(store: SkillStore, slug: str, desc: str, body: str = "Làm theo các bước.") -> None:
    store.save(slug, name=slug, description=desc, body=body, actor="t")


def test_description_rules() -> None:
    assert check_description("Tóm tắt biên bản họp thành việc cần làm.") is None
    assert check_description("Kích hoạt khi cần tóm tắt") is not None
    assert check_description("Use this skill when summarising") is not None
    assert check_description("x" * 1025) is not None


def test_save_list_and_system_skills(store: SkillStore) -> None:
    add(store, "bao-cao-tuan", "Viết báo cáo tuần từ danh sách việc đã làm.")
    slugs = {s.slug: s for s in store.all()}
    assert slugs["bao-cao-tuan"].source == "brain"
    assert {"eve-builder", "ghi-chu", "ingest-source", "query-wiki", "lint-wiki"} <= set(slugs)
    assert slugs["ingest-source"].readonly
    with pytest.raises(InvalidSkillError):
        store.save("x", name="x", description="Kích hoạt khi", body="b", actor="t")
    with pytest.raises(InvalidSkillError):
        store.save("Bad Slug", name="x", description="ok", body="b", actor="t")
    # off and on again; system skills are switched off in the sidecar
    store.set_enabled("bao-cao-tuan", False, actor="t")
    assert not store.get("bao-cao-tuan").enabled
    store.set_enabled("ghi-chu", False, actor="t")
    assert not store.get("ghi-chu").enabled
    assert "ghi-chu" not in {s.slug for s in store.enabled()}
    store.set_enabled("ghi-chu", True, actor="t")
    assert store.get("ghi-chu").enabled
    commit = store.delete("bao-cao-tuan", actor="t")
    assert commit
    store.brain.revert(commit)
    assert store.get("bao-cao-tuan").slug == "bao-cao-tuan"


def test_migrate_flat_skills(store: SkillStore) -> None:
    store.brain.write(
        "skills/sao-luu.md",
        "Chạy sao lưu NAS.",
        {"title": "Sao lưu", "triggers": ["sao lưu", "backup"], "description": "Sao lưu NAS."},
        actor="t",
    )
    assert store.migrate_flat()
    assert not store.brain.exists("skills/sao-luu.md")
    skill = store.get("sao-luu")
    assert "sao lưu, backup" in skill.description
    assert skill.body == "Chạy sao lưu NAS."
    assert store.migrate_flat() is None  # once


def test_finder_suggests_and_loads(store: SkillStore) -> None:
    add(store, "cau-hinh-fortigate", "Cấu hình chính sách tường lửa FortiGate: policy, NAT, VIP.")
    add(store, "viet-email", "Viết email công việc lịch sự, ngắn gọn theo mẫu doanh nghiệp.")
    add(store, "bao-cao-tuan", "Viết báo cáo tuần từ danh sách việc đã làm.")
    finder = SkillFinder(store)
    matches, load = finder.suggest("tạo policy NAT trên FortiGate cho máy chủ web")
    assert matches[0].skill.slug == "cau-hinh-fortigate"
    assert load
    assert finder.suggest("hôm nay trời đẹp quá")[0] == []
    router = finder.router()
    assert "cau-hinh-fortigate" in router
    assert "eve_use_skill" in router
    text = finder.render_suggestions(matches)
    assert "Cấu hình chính sách tường lửa" in text
    assert next(m.skill.slug for m in finder.search("email")) == "viet-email"


def test_use_skill_tool_and_learning(store: SkillStore) -> None:
    titles = ["Cài đặt", "Sao lưu", "Khôi phục", "Giám sát", "Cập nhật", "Gỡ lỗi"]
    long_body = "Mở đầu.\n\n" + "\n\n".join(f"## {t}\n" + ("nội dung " * 200) for t in titles)
    add(store, "so-tay", "Sổ tay vận hành máy chủ.", long_body)
    tools = SkillTools(store, SkillFinder(store))
    text = tools.use({"name": "so-tay", "task": "sao lưu máy chủ"}, CTX)
    assert "## Sao lưu" in text
    assert "## Gỡ lỗi" not in text
    assert "Các phần khác" in text
    assert "## Gỡ lỗi" in tools.use({"name": "so-tay", "section": "Gỡ lỗi"}, CTX)
    assert "No skill named" in tools.use({"name": "khong-co"}, CTX)
    assert store.usage()["so-tay"]["count"] == 2
    # a load the suggestions missed teaches routing that request
    tools.remember_suggested("c1", [], "ghi chép vận hành hằng ngày")
    tools.use({"name": "so-tay"}, CTX)
    assert store.learned("so-tay") == ["ghi chép vận hành hằng ngày"]


def test_render_short_skill_whole(store: SkillStore) -> None:
    add(store, "ngan", "Kỹ năng ngắn.", "## Bước\n1. A")
    assert "1. A" in render_skill(store.get("ngan"))


def test_import_preview_only_text(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("my-skill/SKILL.md", "---\nname: Mẫu\ndescription: Làm mẫu.\n---\nBước 1")
        archive.writestr("my-skill/references/a.md", "tham khảo")
        # Scripts come along since PR 2F (2A table K4): they only ever run in the sandbox.
        archive.writestr("my-skill/scripts/run.sh", "echo chạy trong hộp cát")
        archive.writestr("my-skill/bin/tool.exe", b"MZ")
        archive.writestr("my-skill/.hidden/x.md", "x")
        archive.writestr("my-skill/../evil.md", "x")
    data = read_import(buffer.getvalue(), "my-skill.zip")
    assert data["name"] == "Mẫu"
    assert data["references"] == {
        "references/a.md": "tham khảo",
        "scripts/run.sh": "echo chạy trong hộp cát",
    }
    assert "my-skill/bin/tool.exe" in data["skipped"]
    assert "my-skill/.hidden/x.md" in data["skipped"]
    with pytest.raises(InvalidSkillError):
        read_import(b"not a zip", "x.zip")


def test_chat_prompt_names_skills_and_tool_loads(state: AppState) -> None:
    state.init_vault()
    state.skills.save(
        "cau-hinh-fortigate",
        name="FortiGate",
        description="Cấu hình chính sách tường lửa FortiGate: policy, NAT, VIP.",
        body="## Các bước\n1. Vào Policy & Objects.",
        actor="t",
    )
    used = state.context_runtime.hook_detailed("tạo policy NAT FortiGate", can_load=True)
    assert "cau-hinh-fortigate" in used.text
    assert "Vào Policy & Objects" in used.text  # clear fit: loaded now
    plain = state.context_runtime.hook_detailed("tạo policy NAT FortiGate", can_load=False)
    assert "eve_use_skill" not in plain.text
    assert "Vào Policy & Objects" in plain.text
    hub = state.tooling.hub
    out = asyncio.run(
        hub.call(ToolCall("1", "eve_use_skill", {"name": "cau-hinh-fortigate"}), CTX, Mode.READONLY)
    )
    assert "Vào Policy & Objects" in out.text
    created = asyncio.run(
        hub.call(
            ToolCall(
                "2",
                "skill_create",
                {"name": "Viết email", "description": "Viết email công việc.", "body": "1. Chào"},
            ),
            CTX,
            Mode.SAFE,
        )
    )
    assert created.receipt is not None
    assert created.receipt.label == "Đã tạo kỹ năng «Viết email»"
    assert state.skills.get("viet-email").body == "1. Chào"


def test_skills_api(client: TestClient, owner_secret: str, state: AppState) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    assert client.get("/api/skills").status_code == 200
    made = client.post(
        "/api/skills",
        json={"name": "Báo cáo tuần", "description": "Viết báo cáo tuần.", "body": "1. Gom việc"},
        headers=headers,
    )
    assert made.status_code == 201, made.text
    slug = made.json()["slug"]
    assert slug == "bao-cao-tuan"
    detail = client.get(f"/api/skills/{slug}").json()
    assert detail["body"] == "1. Gom việc"
    bad = client.post(
        "/api/skills",
        json={"name": "X", "description": "Kích hoạt khi cần", "body": "b"},
        headers=headers,
    )
    assert bad.status_code == 400
    upd = client.put(
        f"/api/skills/{slug}",
        json={
            "name": "Báo cáo tuần",
            "description": "Viết báo cáo tuần gọn.",
            "body": "1. Gom việc\n2. Viết",
            "base_hash": detail["content_hash"],
        },
        headers=headers,
    )
    assert upd.status_code == 200, upd.text
    off = client.post(f"/api/skills/{slug}/enabled", json={"enabled": False}, headers=headers)
    assert off.status_code == 200
    assert (
        client.put(
            "/api/skills/ghi-chu",
            json={"name": "x", "description": "y", "body": "z"},
            headers=headers,
        ).status_code
        == 400
    )
    copy = client.post("/api/skills/ghi-chu/copy", headers=headers)
    assert copy.status_code == 201
    exported = client.get(f"/api/skills/{slug}/export")
    assert exported.headers["content-type"] == "application/zip"
    preview = client.post(
        "/api/skills/import/preview?name=bao-cao.zip", content=exported.content, headers=headers
    ).json()
    assert preview["body"].startswith("1. Gom việc")
    imported = client.post(
        "/api/skills/import",
        json={k: preview[k] for k in ("name", "description", "group", "body", "references")},
        headers=headers,
    )
    assert imported.status_code == 201
    assert imported.json()["slug"] == "bao-cao-tuan-2"
    gone = client.delete(f"/api/skills/{slug}", headers=headers)
    assert gone.status_code == 200
    assert client.get(f"/api/skills/{slug}").status_code == 404
    assert client.delete("/api/skills/ghi-chu", headers=headers).status_code == 409


def test_system_skills_are_well_formed(store: SkillStore) -> None:
    system = [s for s in store.all() if s.readonly]
    assert len(system) == 6
    for skill in system:
        assert skill.group == "Hệ thống", skill.slug
        assert skill.name != skill.slug
        assert check_description(skill.description) is None
        assert "## Khi nào dùng" in skill.body


def test_vietnamese_request_finds_english_skill(store: SkillStore) -> None:
    """A Vietnamese request finds a skill written in English (concept table, as the sample)."""
    from eve.skills.concepts import concept_groups

    assert concept_groups("Làm giúp bài trình bày về sao lưu") == [
        (("bai", "trinh", "bay"), ("presentation", "slides", "deck", "pptx", "powerpoint")),
        (("sao", "luu"), ("backup",)),
    ]
    add(store, "pptx", "Create and edit presentation slide decks (.pptx files).")
    add(store, "bao-cao-tuan", "Viết báo cáo công việc hằng tuần.")
    ranked = SkillFinder(store).rank("làm slide thuyết trình cho cuộc họp")
    assert ranked
    assert ranked[0].skill.slug == "pptx"


def test_import_can_replace_a_skill_of_the_same_name(store: SkillStore) -> None:
    """As the sample: an import of a name the Brain has may write over it (switch kept)."""
    add(store, "hop", "Tóm tắt biên bản họp.")
    store.set_enabled("hop", False, actor="t")
    store.import_skill(
        "hop",
        name="hop",
        description="Tóm tắt biên bản họp thành việc cần làm.",
        body="## Cách làm\n\n1. Đọc.\n",
        group="Văn phòng",
        references={"mau.md": "# Mẫu\n"},
        actor="t",
        replace=True,
    )
    skill = store.get("hop")
    assert skill.description == "Tóm tắt biên bản họp thành việc cần làm."
    assert skill.group == "Văn phòng"
    assert skill.enabled is False
    assert "mau.md" in skill.references
    assert store.base_slug("Họp giao ban") == "hop-giao-ban"
