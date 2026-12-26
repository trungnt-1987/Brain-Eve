# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The split on first start: the single database of v0.0.x becomes core.db and "Brain chính"."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import stat
from collections.abc import Iterator
from pathlib import Path

import pytest

from eve import __main__ as cli
from eve.app import build_core
from eve.backup.archive import list_backups, verify_backup
from eve.brains import split as split_module
from eve.brains.layout import brain_paths
from eve.brains.manager import LegacyLayoutError
from eve.brains.split import split, split_on_start
from eve.core import migrate
from eve.core.config import Settings, get_settings
from eve.models import metadata
from eve.security.columns import BRAIN_ENCRYPTED, CORE_ENCRYPTED
from eve.security.vault import Vault, init_master_key

NOW = "2026-11-20 10:00:00"
TOTP = "JBSWY3DPEHPK3PXP"
SECRETS = {
    # A v0.0.x database names AI keys engine.*; the split moves them to core as models.*.
    "engine.anthropic.api_key": "sk-ant-test",  # core
    "push.vapid_private_key": "vapid-test",  # core: push.
    "channel.telegram.bot_token": "123:telegram-test",  # Brain
}
CORE_TABLE_ROWS = {"users": 1, "auth_sessions": 1, "audit_events": 2, "push_subscriptions": 1}


def _url(path: Path) -> str:
    return f"sqlite:///{path.as_posix()}"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rows(path: Path, sql: str) -> list[tuple[object, ...]]:
    con = sqlite3.connect(path)
    try:
        return list(con.execute(sql).fetchall())
    finally:
        con.close()


HASH_MARK = "$argon2id$v=19$m=65536,t=3,p=4$split-test-marker"
CSRF_MARK = "csrf-split-test-marker"


def make_legacy(settings: Settings, revision: str = "0011_chat_list") -> Vault:
    """A data folder as v0.0.x left it: eve.db, data/brain and the master key."""
    init_master_key(settings.resolved_master_key_file)
    master = Vault.from_file(settings.resolved_master_key_file)
    db = settings.legacy_database_path
    migrate.upgrade(_url(db), revision)
    con = sqlite3.connect(db)
    con.execute("PRAGMA foreign_keys=OFF")
    con.execute(
        "insert into users (id, username, password_hash, totp_secret_enc, role, is_active,"
        " failed_logins, lockouts, created_at, updated_at)"
        " values (1, 'trung', ?, ?, 'owner', 1, 0, 0, ?, ?)",
        (HASH_MARK, master.encrypt(TOTP), NOW, NOW),
    )
    con.execute(
        "insert into auth_sessions (id, user_id, created_at, last_seen_at, expires_at,"
        " csrf_token, pin_failed) values ('s1', 1, ?, ?, ?, ?, 0)",
        (NOW, NOW, NOW, CSRF_MARK),
    )
    for n in (1, 2):
        con.execute(
            "insert into audit_events (id, ts, actor, action, outcome)"
            " values (?, ?, 'trung', 'auth.login', 'success')",
            (n, NOW),
        )
    con.execute(
        "insert into push_subscriptions (id, endpoint, p256dh, auth, failures, created_at)"
        " values (1, 'https://push.example/1', 'p', 'a', 0, ?)",
        (NOW,),
    )
    for name, value in SECRETS.items():
        con.execute(
            "insert into secrets (name, ciphertext, created_at, updated_at) values (?, ?, ?, ?)",
            (name, master.encrypt(value), NOW, NOW),
        )
    con.execute(
        "insert into mcp_servers (id, name, transport, enabled, config, default_level,"
        " trust_annotations, created_at, updated_at)"
        " values ('m1', 'files', 'stdio', 1, ?, 'readonly', 0, ?, ?)",
        (master.encrypt('{"command": "files"}'), NOW, NOW),
    )
    con.execute(
        "insert into conversations (id, user_id, title, engine, created_at, updated_at)"
        " values ('c1', 1, 'Hello', 'eve', ?, ?)",
        (NOW, NOW),
    )
    for role, text in (("user", "xin chao Eve"), ("assistant", "chao anh Trung")):
        con.execute(
            "insert into chat_messages (conversation_id, role, content, input_tokens,"
            " output_tokens, tokens_estimated, status, created_at)"
            " values ('c1', ?, ?, 0, 0, 0, 'done', ?)",
            (role, text, NOW),
        )
    con.execute(
        "insert into tool_results (id, conversation_id, tool, ciphertext, chars, created_at,"
        " expires_at) values ('t1', 'c1', 'files.read', ?, 6, ?, '2099-01-01 00:00:00')",
        (master.encrypt("result"), NOW),
    )
    con.commit()
    con.close()
    notes = settings.resolved_brain_dir / "notes"
    notes.mkdir(parents=True)
    (notes / "a.md").write_text("ghi chu", encoding="utf-8")
    return master


@pytest.fixture
def legacy(settings: Settings) -> Vault:
    return make_legacy(settings)


def _listing(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): _sha(p) for p in sorted(root.rglob("*")) if p.is_file()}


def test_split_moves_everything_and_the_server_opens_it(settings: Settings, legacy: Vault) -> None:
    report = split(settings)
    assert report.ok, report.errors
    assert report.action == "split"
    assert report.committed
    assert report.revision == "0011_chat_list"
    assert {t: report.tables[t] for t in CORE_TABLE_ROWS} == CORE_TABLE_ROWS
    assert report.tables["chat_messages"] == 2
    assert report.core_secrets == ["models.anthropic.api_key", "push.vapid_private_key"]
    assert report.brain_secrets == ["channel.telegram.bot_token"]
    assert report.vault_moves is True
    assert report.needed_bytes > report.database_bytes > 0
    brain_id = report.brain_id
    assert brain_id is not None
    data = settings.data_dir
    # Files in their final place; eve.db kept, never deleted.
    assert not settings.legacy_database_path.exists()
    assert (data / "eve.db.truoc-tach").is_file()
    assert not settings.resolved_brain_dir.exists()
    paths = brain_paths(settings, brain_id)
    assert (paths.vault_dir / "notes" / "a.md").read_text(encoding="utf-8") == "ghi chu"
    assert not (data / ".split-tmp").exists()
    assert not (data / ".split.lock").exists()
    if os.name == "posix":  # Windows: the folder says who may open it
        assert stat.S_IMODE(paths.key_file.stat().st_mode) == 0o600
    assert report.reencrypted == {
        "secrets.ciphertext": 1,
        "mcp_servers.config": 1,
        "tool_results.ciphertext": 1,
        "approvals.arguments_enc": 0,
        "chatbot_messages.text_enc": 0,
        "chatbot_customers.profile_enc": 0,
        "chatbot_events.text_enc": 0,
        "chatbot_chats.note_enc": 0,
        "chatbot_chats.draft_enc": 0,
        "chatbot_chats.last_preview_enc": 0,
        "chatbot_agent_notes.text_enc": 0,
        "chatbot_avatars.data_enc": 0,
        "chatbot_member_avatars.data_enc": 0,
        "improvement_cases.input_enc": 0,
        "improvement_cases.contract_enc": 0,
        "improvement_trials.output_enc": 0,
        "improvement_experiments.failure": 0,
        "work_changes.before": 0,
        "meetings.audio_key_enc": 0,
        "meeting_members.contact_enc": 0,
    }
    # The backup taken first is a verified format-1 archive.
    archives = list_backups(settings.resolved_backup_dir)
    assert len(archives) == 1
    checked = verify_backup(archives[0].path)
    assert checked.ok
    assert checked.manifest["format"] == 1
    # Table placement.
    core_tables = {r[0] for r in _rows(data / "core.db", "select name from sqlite_master")}
    brain_tables = {r[0] for r in _rows(paths.db_file, "select name from sqlite_master")}
    assert set(CORE_TABLE_ROWS) <= core_tables
    assert set(CORE_TABLE_ROWS).isdisjoint(brain_tables)
    assert _rows(paths.db_file, "select name from secrets") == [("channel.telegram.bot_token",)]
    assert not (data / "core.db-wal").exists()
    assert not paths.db_file.with_name("brain.db-wal").exists()

    core = build_core(settings)
    try:
        state = core.brains.default()
        assert state.brain_id == brain_id
        info = core.brains.info(brain_id)
        assert (info.label, info.is_default, info.legacy_webhooks) == ("Bộ não chính", True, True)
        assert core.brains.legacy() is state
        # Every token opens with the key it now lives under.
        assert (
            state.secrets.get("channel.telegram.bot_token") == SECRETS["channel.telegram.bot_token"]
        )
        assert core.secrets.get("models.anthropic.api_key") == SECRETS["engine.anthropic.api_key"]
        assert state.secrets.get("models.anthropic.api_key") == SECRETS["engine.anthropic.api_key"]
        token = _rows(data / "core.db", "select totp_secret_enc from users")[0][0]
        assert core.vault.decrypt(str(token)) == TOTP
        config = _rows(paths.db_file, "select config from mcp_servers")[0][0]
        assert state.vault.decrypt(str(config)) == '{"command": "files"}'
        with pytest.raises(Exception, match="cannot decrypt"):
            core.vault.decrypt(str(config))
        # Chats and their search index came along.
        hits = _rows(
            paths.db_file,
            "select rowid from chat_messages_fts where chat_messages_fts match 'Trung'",
        )
        assert len(hits) == 1
        assert state.brain.root == paths.vault_dir
        events = [(e.action, e.brain_id) for e in core.audit.recent(10)]
        assert ("brains.split", brain_id) in events
        assert ("auth.login", None) in events  # from before the split: no Brain
    finally:
        core.brains.close()
        core.db.dispose()

    again = split(settings)
    assert again.ok
    assert again.action == "already-split"


def test_the_brain_file_keeps_no_trace_of_core_data(settings: Settings, legacy: Vault) -> None:
    """Dropped tables and deleted rows must not survive in free pages of brain.db, which 2b-2
    can export on its own (security review 26/11, finding L1)."""
    key_token = _rows(
        settings.legacy_database_path,
        "select ciphertext from secrets where name = 'engine.anthropic.api_key'",
    )[0][0]
    report = split(settings)
    assert report.ok, report.errors
    assert report.brain_id is not None
    raw = brain_paths(settings, report.brain_id).db_file.read_bytes()
    for marker in (HASH_MARK, CSRF_MARK, str(key_token), "https://push.example/1"):
        assert marker.encode() not in raw, marker
    core = (settings.data_dir / "core.db").read_bytes()
    assert HASH_MARK.encode() in core  # the account moved, it did not vanish


def test_a_failure_before_core_db_leaves_the_old_data_untouched(
    settings: Settings, legacy: Vault, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = _sha(settings.legacy_database_path)

    def broken(_: Path) -> None:
        raise split_module.SplitError("disk error while compacting")

    monkeypatch.setattr(split_module, "_compact", broken)
    report = split(settings)
    assert not report.ok
    assert report.errors == ["disk error while compacting"]
    assert "eve.db and the notes folder were not changed" in report.notes
    assert "the backup of this attempt was removed" in report.notes
    assert report.backup is None
    assert not list_backups(settings.resolved_backup_dir)  # a start loop leaves no pile
    assert _sha(settings.legacy_database_path) == before
    assert (settings.resolved_brain_dir / "notes" / "a.md").exists()
    assert not (settings.data_dir / "core.db").exists()
    assert not (settings.data_dir / ".split-tmp").exists()
    assert not settings.brains_dir.exists() or not any(settings.brains_dir.iterdir())
    assert not settings.brain_keys_dir.exists() or not any(settings.brain_keys_dir.iterdir())
    monkeypatch.undo()
    assert split(settings).ok  # and it runs again from the start


def test_stopped_after_core_db_is_finished_by_the_next_run(
    settings: Settings, legacy: Vault, monkeypatch: pytest.MonkeyPatch
) -> None:
    def crash(_: Path) -> Path:
        raise OSError("disk went away")

    monkeypatch.setattr(split_module, "_keep_legacy", crash)
    first = split(settings)
    assert not first.ok
    assert first.committed
    assert "core.db is in place: start Eve again to finish" in first.notes[-1]
    assert first.backup is not None  # kept once core.db is in place
    assert Path(first.backup).is_file()
    with pytest.raises(LegacyLayoutError):  # the app still refuses: eve.db is there
        build_core(settings)
    monkeypatch.undo()
    second = split(settings)
    assert second.ok, second.errors
    assert (second.action, second.brain_id) == ("finish", first.brain_id)
    assert not settings.legacy_database_path.exists()
    assert (settings.data_dir / "eve.db.truoc-tach").is_file()


def test_leftovers_of_a_killed_run_are_cleaned(settings: Settings, legacy: Vault) -> None:
    tmp = settings.data_dir / ".split-tmp"
    (tmp / "brains" / "deadbeef").mkdir(parents=True)
    (tmp / "attempt.json").write_text('{"brain_id": "deadbeef"}', encoding="utf-8")
    stale = brain_paths(settings, "deadbeef").key_file
    init_master_key(stale)
    report = split(settings)
    assert report.ok, report.errors
    assert not stale.exists()
    assert report.brain_id != "deadbeef"


def test_refuses_while_the_old_eve_holds_the_database(settings: Settings, legacy: Vault) -> None:
    con = sqlite3.connect(settings.legacy_database_path)
    try:
        con.execute("select count(*) from users").fetchone()
        report = split(settings)
    finally:
        con.close()
    assert not report.ok
    assert report.errors == ["eve.db is open in another process: stop the old Eve first"]
    assert settings.legacy_database_path.exists()
    assert not list_backups(settings.resolved_backup_dir)


@pytest.mark.skipif(os.name != "posix", reason="flock")
def test_one_split_at_a_time(settings: Settings, legacy: Vault) -> None:
    import fcntl

    lock = settings.data_dir / ".split.lock"
    with lock.open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        report = split(settings)
    assert report.errors == ["another split of eve.db is running"]
    assert not list_backups(settings.resolved_backup_dir)


def test_a_database_error_is_reported_not_raised(
    settings: Settings, legacy: Vault, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(split_module, "copy_sqlite", broken)
    report = split(settings)
    assert report.errors == ["OperationalError: disk I/O error"]
    assert "the backup of this attempt was removed" in report.notes
    assert not list_backups(settings.resolved_backup_dir)
    assert settings.legacy_database_path.exists()


def test_an_older_v0_database_is_brought_up_first(settings: Settings) -> None:
    make_legacy(settings, revision="0010_ui_layout")  # no pinned/archived/unread columns yet
    report = split(settings)
    assert report.ok, report.errors
    assert report.revision == "0010_ui_layout"
    paths = brain_paths(settings, str(report.brain_id))
    assert migrate.current(paths.db_url) == "0045_status_indexes"


def test_a_database_past_the_split_is_refused(settings: Settings, legacy: Vault) -> None:
    migrate.upgrade(_url(settings.legacy_database_path))
    report = split(settings)
    assert not report.ok
    assert report.errors == [
        "eve.db is at revision 0045_status_indexes, expected one up to 0011_chat_list"
    ]
    assert not list_backups(settings.resolved_backup_dir)  # refused before the backup


def test_notes_outside_the_data_folder_stay_put(
    tmp_path: Path, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = tmp_path / "notes-elsewhere"
    settings = settings.model_copy(update={"brain_dir": outside})
    make_legacy(settings)
    report = split(settings)
    assert report.ok, report.errors
    assert (outside / "notes" / "a.md").exists()
    core = build_core(settings)
    try:
        info = core.brains.info(str(report.brain_id))
        assert info.vault_dir == str(outside.resolve())
        assert core.brains.default().brain.root == outside.resolve()
    finally:
        core.brains.close()
        core.db.dispose()


def test_an_empty_core_db_from_a_server_start_is_replaced(
    settings: Settings, legacy: Vault
) -> None:
    migrate.upgrade(settings.resolved_database_url, tree="core")
    report = split(settings)
    assert report.ok, report.errors
    assert _rows(settings.data_dir / "core.db", "select count(*) from users") == [(1,)]


def test_core_db_with_other_accounts_is_not_overwritten(settings: Settings, legacy: Vault) -> None:
    core = settings.data_dir / "core.db"
    migrate.upgrade(_url(core), tree="core")
    con = sqlite3.connect(core)
    con.execute(
        "insert into users (id, username, password_hash, role, is_active, failed_logins,"
        " lockouts, created_at, updated_at, pin_failed)"
        " values (7, 'other', 'x', 'owner', 1, 0, 0, ?, ?, 0)",
        (NOW, NOW),
    )
    con.commit()
    con.close()
    report = split(settings)
    assert not report.ok
    assert "core.db already holds data" in report.errors[0]
    assert settings.legacy_database_path.exists()


def test_nothing_to_split_on_a_new_install(settings: Settings) -> None:
    report = split(settings)
    assert report.ok
    assert report.action == "nothing-to-split"
    split_on_start(settings)  # a new install: nothing printed, nothing written
    assert not (settings.data_dir / "core.db").exists()


def test_the_app_alone_refuses_the_old_layout(settings: Settings, legacy: Vault) -> None:
    with pytest.raises(LegacyLayoutError, match=r"it backs up eve\.db and splits it"):
        build_core(settings)
    assert not (settings.data_dir / "core.db").exists()


# ----------------------------------------------------------------------------- the CLI
@pytest.fixture
def env(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[Settings]:
    monkeypatch.setenv("EVE_BRAIN_MIN_FREE_MB", "0")
    get_settings.cache_clear()
    yield settings
    get_settings.cache_clear()


def test_the_first_start_splits_once(
    env: Settings, legacy: Vault, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["brains", "list"]) == 78  # other commands only refuse
    assert "it backs up eve.db and splits it" in capsys.readouterr().err
    assert cli.main(["backup", "create"]) == 0  # still works on the old layout: format 1
    assert verify_backup(list_backups(env.resolved_backup_dir)[0].path).manifest["format"] == 1
    capsys.readouterr()
    assert cli.main(["db", "upgrade"]) == 0  # what the container runs before "eve serve"
    out = capsys.readouterr().out
    assert "eve.db of Eve v0.0.x found" in out
    assert "split of eve.db: split" in out
    assert "* users: 1" in out
    assert "server-wide secrets -> core.db: models.anthropic.api_key, push.vapid_private_key" in out
    assert "sk-ant-test" not in out
    brain_id = re.search(r"Bộ não chính: ([a-z0-9]{8})", out)
    assert brain_id is not None
    assert f"NEW KEY {brain_paths(env, brain_id.group(1)).key_file}" in out
    assert "OK" in out
    assert cli.main(["brains", "list"]) == 0
    assert f"{brain_id.group(1)}  Bộ não chính  (default)" in capsys.readouterr().out
    assert cli.main(["db", "upgrade"]) == 0
    assert "split of eve.db" not in capsys.readouterr().out  # only once
    assert cli.main(["backup", "create"]) == 0  # after the split: core and every Brain
    newest = verify_backup(list_backups(env.resolved_backup_dir)[0].path).manifest
    assert (newest["format"], newest["brains"]) == (2, [brain_id.group(1)])


def test_serve_splits_before_it_starts(
    env: Settings, legacy: Vault, monkeypatch: pytest.MonkeyPatch
) -> None:
    import uvicorn

    started: list[str] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **_: started.append(app))
    assert cli.main(["serve"]) == 0
    assert started == ["eve.app:create_app"]
    assert not env.legacy_database_path.exists()
    assert (env.data_dir / "eve.db.truoc-tach").is_file()


def test_a_failed_split_stops_the_start(env: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    make_legacy(env)
    migrate.upgrade(_url(env.legacy_database_path))
    assert cli.main(["serve"]) == 78
    captured = capsys.readouterr()
    assert "FAILED" in captured.out
    assert (
        "the split of eve.db did not finish: eve.db is at revision 0045_status_indexes"
        in captured.err
    )
    assert env.legacy_database_path.exists()
    assert not (env.data_dir / "core.db").exists()


# ------------------------------------------------------------------- encrypted columns
_ENCRYPT_CALL = re.compile(r"\b_?vault\.encrypt\(")
#: Modules that store Fernet tokens, and the columns they fill (security/columns.py).
_KNOWN = {
    "eve/auth/service.py": {"users.totp_secret_enc"},
    "eve/security/secrets.py": {"secrets.ciphertext"},
    "eve/mcp/external.py": {"mcp_servers.config"},
    "eve/mcp/results.py": {"tool_results.ciphertext"},
    "eve/approvals/service.py": {"approvals.arguments_enc"},
    "eve/chatbots/store.py": {
        "chatbot_messages.text_enc",
        "chatbot_customers.profile_enc",
        "chatbot_events.text_enc",
        "chatbot_chats.note_enc",
        "chatbot_chats.draft_enc",
        "chatbot_chats.last_preview_enc",
        "chatbot_agent_notes.text_enc",
        "chatbot_avatars.data_enc",
        "chatbot_member_avatars.data_enc",
    },
    "eve/improvement/cases.py": {"improvement_cases.input_enc", "improvement_cases.contract_enc"},
    "eve/work/service.py": {"work_changes.before"},
    "eve/meetings/service.py": {"meetings.audio_key_enc"},
    "eve/meetings/members.py": {"meeting_members.contact_enc"},
    "eve/improvement/experiments.py": {
        "improvement_trials.output_enc",
        "improvement_experiments.failure",
    },
    # Files, not columns: rotated by Blobs.rotate in ``eve keys rotate``.
    "eve/improvement/blobs.py": set(),
}


def test_every_encrypted_column_is_listed() -> None:
    # A new ``vault.encrypt`` call stores a token somewhere: list its column in
    # eve/security/columns.py (key rotation and the split walk that list), then add it here.
    root = Path(__file__).resolve().parent.parent
    callers = {
        p.relative_to(root).as_posix()
        for p in (root / "eve").rglob("*.py")
        if _ENCRYPT_CALL.search(p.read_text(encoding="utf-8"))
    }
    assert callers == set(_KNOWN)
    listed = {f"{c.table}.{c.column}" for c in (*CORE_ENCRYPTED, *BRAIN_ENCRYPTED)}
    assert listed == set().union(*_KNOWN.values())
    for spec in (*CORE_ENCRYPTED, *BRAIN_ENCRYPTED):
        table = metadata.tables[spec.table]
        assert spec.column in table.c
        assert spec.key in table.c
