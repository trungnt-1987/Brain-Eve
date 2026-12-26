# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/files``: the Tệp tin page (v0.0.3 C6)."""

from __future__ import annotations

import io
import os
import unicodedata
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from eve.brain.store import BrainStore
from eve.core.errors import ConflictError
from eve.files.area import FileArea, FilePathError, sanitize_name
from eve.security.models import AuditEvent
from eve.state import AppState
from tests.conftest import login


@pytest.fixture
def area(tmp_path: Path) -> FileArea:
    store = BrainStore(tmp_path / "vault")
    store.init()
    return FileArea(store)


def _log(store: BrainStore) -> list[str]:
    return store.repo.run("log", "--format=%s").splitlines()


def test_requires_session(client: TestClient) -> None:
    assert client.get("/api/files/list").status_code == 401
    assert client.get("/api/files/raw?path=README.md").status_code == 401


def test_paths_never_leave_the_brain(area: FileArea, tmp_path: Path) -> None:
    for bad in ["../x", "a/../../b", ".git/config", "notes/.hidden", "a\x00b"]:
        with pytest.raises(FilePathError):
            area.resolve(bad)
    (tmp_path / "outside").mkdir()
    os.symlink(tmp_path / "outside", area.root / "link")
    with pytest.raises(FilePathError):
        area.resolve("link/x.txt")
    names = [e.name for e in area.list_dir("")]
    assert "link" not in names
    assert ".git" not in names
    assert names[0] == "00 - Dashboard"
    assert "agents" in names
    assert "README.md" in names


def test_sanitize_name_keeps_vietnamese() -> None:
    assert sanitize_name("Báo cáo (bản 2).md") == "Báo cáo (bản 2).md"
    assert sanitize_name("a:b*c?.txt") == "a_b_c_.txt"
    with pytest.raises(FilePathError):
        sanitize_name("..")
    # QA3-011: an emoji stays, as in the name of a note (it used to become "_" silently).
    assert sanitize_name("Báo cáo tháng 12 😀.txt") == "Báo cáo tháng 12 😀.txt"
    assert sanitize_name("Gia đình 👨‍👩‍👧 👍🏽 ❤️.md") == "Gia đình 👨‍👩‍👧 👍🏽 ❤️.md"
    assert sanitize_name("a<b>|c`d$.txt") == "a_b__c_d_.txt"


def _mac(name: str) -> str:
    """The same name as a Mac writes it: each accent a character of its own."""
    return unicodedata.normalize("NFD", name)


def test_a_name_from_a_mac_keeps_its_letters(area: FileArea, tmp_path: Path) -> None:
    """QA2-19: "Báo cáo" in decomposed form became "Ba_o ca_o"."""
    assert sanitize_name(_mac("Báo cáo quý 4 đã duyệt.docx")) == "Báo cáo quý 4 đã duyệt.docx"
    assert area.create("", _mac("Hợp đồng"), kind="dir", actor="t").path == "Hợp đồng"
    # The folder is found under either form, no second one appears beside it.
    assert area.create(_mac("Hợp đồng"), _mac("Bản nháp.md"), kind="file", actor="t").path == (
        "Hợp đồng/Bản nháp.md"
    )
    upload = tmp_path / "up"
    upload.write_bytes(b"x")
    placed = area.place_upload(upload, _mac("Hợp đồng"), _mac("Đã ký.pdf"), actor="t")
    assert placed.path == "Hợp đồng/Đã ký.pdf"
    # Notes: the same name typed on two computers is one note.
    store = area.store
    store.write("notes/Cà phê.md", "một", actor="t")
    with pytest.raises(ConflictError):
        store.write(_mac("notes/Cà phê.md"), "hai", actor="t", create_only=True)
    assert store.write(_mac("notes/Trà sữa/Đá.md"), "ba", actor="t").note.path == (
        "notes/Trà sữa/Đá.md"
    )


def test_a_file_already_there_under_a_decomposed_name_still_works(area: FileArea) -> None:
    folder, note = _mac("Tài liệu"), _mac("Tài liệu/Cà phê.md")
    (area.root / folder).mkdir()
    (area.root / note).write_text("cũ", encoding="utf-8")
    assert [e.path for e in area.list_dir("") if e.name == folder] == [folder]
    assert area.read_text(note).text == "cũ"
    assert area.store.read(note).body == "cũ"
    assert area.store.write(note, "mới", actor="t").note.path == note
    assert area.create(folder, "Thêm.md", kind="file", actor="t").path == f"{folder}/Thêm.md"
    assert area.rename(note, _mac("Cà phê.md"), actor="t").path == f"{folder}/Cà phê.md"
    area.delete(folder, actor="t")
    assert not (area.root / folder).exists()


def test_create_save_rename_delete_are_commits(area: FileArea) -> None:
    folder = area.create("notes", "Dự án", kind="dir", actor="o")
    assert folder.commit
    made = area.create("notes/Dự án", "kế hoạch.txt", kind="file", actor="o")
    text = area.read_text(made.path)
    assert text.text == ""
    saved = area.write_text(made.path, "xin chào", base_hash=text.content_hash, actor="o")
    assert saved.commit
    from eve.core.errors import ConflictError

    with pytest.raises(ConflictError):
        area.write_text(made.path, "x", base_hash=text.content_hash, actor="o")
    renamed = area.rename("notes/Dự án", "Dự án mới", actor="o")
    assert renamed.path == "notes/Dự án mới"
    assert area.read_text("notes/Dự án mới/kế hoạch.txt").text == "xin chào"
    tracked = area.store.repo.run("ls-files", "-z").split("\0")
    assert "notes/Dự án mới/kế hoạch.txt" in tracked
    assert not any(p.startswith("notes/Dự án/") for p in tracked)
    gone = area.delete("notes/Dự án mới", actor="o")
    assert gone.commit
    assert not (area.root / "notes/Dự án mới").exists()
    area.store.revert(gone.commit)  # Hoàn tác
    assert area.read_text("notes/Dự án mới/kế hoạch.txt").text == "xin chào"
    assert _log(area.store)[0].startswith("Revert")


def test_system_folders_and_root_are_kept(area: FileArea) -> None:
    for path in ["", "memory", "skills", "notes"]:
        with pytest.raises(FilePathError):
            area.delete(path, actor="o")
        if path:
            with pytest.raises(FilePathError):
                area.rename(path, "x", actor="o")
    # Inside them, files can be changed.
    area.create("memory", "a.txt", kind="file", actor="o")
    assert area.delete("memory/a.txt", actor="o").commit


def _part(area: FileArea, folder: str, data: bytes) -> Path:
    tmp = area.root / folder / ".upload-y.part"
    tmp.write_bytes(data)
    return tmp


def test_upload_takes_a_free_name_and_large_files_stay_out_of_git(
    area: FileArea, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def put(name: str, data: bytes) -> str:
        _rel, target = area.upload_target("notes", name)
        tmp = target.parent / ".upload-x.part"
        tmp.write_bytes(data)
        change = area.place_upload(tmp, "notes", name, actor="o")
        return f"{change.path}|{change.commit is not None}"

    assert put("bao-cao.pdf", b"%PDF-1") == "notes/bao-cao.pdf|True"
    assert put("bao-cao.pdf", b"%PDF-2") == "notes/bao-cao_1.pdf|True"
    monkeypatch.setattr("eve.files.area.GIT_MAX_BYTES", 3)
    assert put("video.mp4", b"12345") == "notes/video.mp4|False"
    assert (area.root / "notes/video.mp4").read_bytes() == b"12345"
    # QA3-009: the page can ask first what a delete would not give back.
    assert area.unrecoverable("notes/video.mp4") == 1
    assert area.unrecoverable("notes/bao-cao.pdf") == 0
    area.create("notes", "Phim", kind="dir", actor="o")
    area.place_upload(_part(area, "notes/Phim", b"123456"), "notes/Phim", "b.mp4", actor="o")
    area.place_upload(_part(area, "notes/Phim", b"1"), "notes/Phim", "c.txt", actor="o")
    assert area.unrecoverable("notes/Phim") == 1
    with pytest.raises(FilePathError):
        area.unrecoverable("memory")
    # Deleting a file git never had: no commit, nothing to undo.
    assert area.delete("notes/video.mp4", actor="o").commit is None


def test_search_by_name_and_content(area: FileArea) -> None:
    area.write_text(
        "notes/Báo cáo tháng.md", "Doanh thu\nKhách hàng Nga đã ký", base_hash=None, actor="o"
    )
    area.write_text("notes/x.json", '{"a": 1}', base_hash=None, actor="o")
    by_name = area.search("bao cao", content=False)
    assert [h.path for h in by_name] == ["notes/Báo cáo tháng.md"]
    by_text = area.search("khach hang", content=True)
    assert by_text[0].path == "notes/Báo cáo tháng.md"
    assert by_text[0].line == 2
    assert "Nga" in (by_text[0].snippet or "")
    assert area.search("a", content=True) == []  # two letters at least


def test_zip_keeps_tree_and_refuses_huge(area: FileArea, monkeypatch: pytest.MonkeyPatch) -> None:
    area.create("notes", "trống", kind="dir", actor="o")
    area.write_text("notes/a/b.txt", "b", base_hash=None, actor="o")
    name, tmp = area.zip_folder("notes")
    try:
        assert name == "notes.zip"
        with zipfile.ZipFile(tmp) as archive:
            names = set(archive.namelist())
        assert "a/b.txt" in names
        assert "trống/" in names
    finally:
        tmp.unlink()
    monkeypatch.setattr("eve.files.area.ZIP_MAX_FILES", 1)
    area.write_text("notes/a/c.txt", "c", base_hash=None, actor="o")
    assert area.measure("notes").too_large
    from eve.files.area import FolderTooLargeError

    with pytest.raises(FolderTooLargeError):
        area.zip_folder("notes")


def test_http_routes(client: TestClient, owner_secret: str, state: AppState) -> None:
    csrf = login(client, owner_secret)
    h = {"X-CSRF-Token": csrf}
    listing = client.get("/api/files/list").json()
    assert listing["path"] == ""
    assert listing["upload_max_bytes"] == 100 * 1024 * 1024
    made = client.post(
        "/api/files/create", json={"folder": "notes", "name": "a.txt", "kind": "file"}, headers=h
    )
    assert made.status_code == 201, made.text
    text = client.get("/api/files/text?path=notes/a.txt").json()
    saved = client.put(
        "/api/files/text",
        json={"path": "notes/a.txt", "text": "xin chào", "base_hash": text["content_hash"]},
        headers=h,
    )
    assert saved.status_code == 200
    assert saved.json()["commit"]
    up = client.post(
        "/api/files/upload?folder=notes&name=Ảnh chụp.svg",
        content=b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
        headers=h,
    )
    assert up.status_code == 201, up.text
    path = up.json()["path"]
    raw = client.get(f"/api/files/raw?path={path}")
    assert raw.status_code == 200
    assert "sandbox" in raw.headers["content-security-policy"]
    assert raw.headers["content-disposition"].startswith("inline")
    assert "filename*=UTF-8''%E1%BA%A2nh" in raw.headers["content-disposition"]
    txt = client.get("/api/files/raw?path=notes/a.txt")
    assert txt.headers["content-disposition"].startswith("attachment")
    assert txt.headers["content-type"] == "application/octet-stream"
    zipped = client.get("/api/files/zip?path=notes")
    assert zipped.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zipped.content)) as archive:
        assert "a.txt" in archive.namelist()
    renamed = client.post(
        "/api/files/rename", json={"path": "notes/a.txt", "name": "b.txt"}, headers=h
    )
    assert renamed.json()["path"] == "notes/b.txt"
    # QA3-010: a refusal names its reason, so the page can say it in the owner's language.
    taken = client.post(
        "/api/files/create", json={"folder": "notes", "name": "b.txt", "kind": "file"}, headers=h
    )
    assert taken.status_code == 409
    assert taken.json()["error"]["details"]["reason"] == "name_exists"
    bad = client.post(
        "/api/files/create", json={"folder": "notes", "name": "..", "kind": "dir"}, headers=h
    )
    assert bad.json()["error"]["details"]["reason"] == "invalid_name"
    assert client.get("/api/files/delete/check?path=notes/b.txt").json() == {"unrecoverable": 0}
    assert client.get("/api/files/delete/check?path=notes/none.txt").status_code == 404
    deleted = client.post("/api/files/delete", json={"path": "notes/b.txt"}, headers=h)
    assert deleted.status_code == 200
    assert deleted.json()["commit"]
    assert client.post("/api/files/delete", json={"path": "memory"}, headers=h).status_code == 400
    assert client.get("/api/files/list?path=../").status_code == 400
    found = client.get("/api/files/search?q=anh&scope=name").json()
    assert [f["path"] for f in found] == [path]
    with state.core.db.session() as db:
        actions = {e.action for e in db.query(AuditEvent).all()}
    assert {"files.upload", "files.delete", "files.rename", "files.zip"} <= actions


def test_upload_limit(client: TestClient, owner_secret: str, state: AppState) -> None:
    csrf = login(client, owner_secret)
    state.settings.files_max_upload_mb = 1
    big = client.post(
        "/api/files/upload?name=x.bin",
        content=b"0" * (1024 * 1024 + 1),
        headers={"X-CSRF-Token": csrf},
    )
    assert big.status_code == 413
    assert not [p for p in state.brain.root.iterdir() if p.name.startswith(".upload-")]


def test_ignored_files_stay_out_of_git(area: FileArea) -> None:
    """check-ignore must still answer while every other git call takes paths literally."""
    store = area.store
    gitignore = store.root / ".gitignore"
    old = gitignore.read_text(encoding="utf-8") if gitignore.exists() else ""
    gitignore.write_text(old + "rieng/\n", encoding="utf-8")
    assert store.repo.ignored(["rieng/a.md", "rieng/Dự án.md", "notes/x.md"]) == {
        "rieng/a.md",
        "rieng/Dự án.md",
    }
    made = area.create("", "rieng", kind="dir", actor="t")
    assert made.commit is None
    (store.root / "rieng" / "a.md").write_text("bí mật", encoding="utf-8")
    assert area._committable("rieng") == []
    assert "rieng/a.md" not in store.repo.run("ls-files")
