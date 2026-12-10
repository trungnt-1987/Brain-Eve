# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""PR 2F: the shared sandbox (client, agent, ``eve_sandbox_run``), skills with scripts and the
security-audit skill (workspaces, report tools, routes).

The agent runs here in its test mode (``--insecure-same-uid``, never as root): jobs share the
agent's user, so this checks the protocol, limits and cleanup; the isolation between users,
the missing network and the capabilities are checked on the real image in CI (Docker job).
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.audit.tools import AuditTools, _check_file
from eve.audit.workspace import AuditWorkspaces, WorkspaceError, repo_name
from eve.brain.store import BrainStore
from eve.mcp.types import Receipt, ToolContext, ToolError
from eve.sandbox.client import SandboxClient, SandboxError, SandboxJob, build_archive
from eve.sandbox.tools import SandboxTools
from eve.skills.store import SkillStore, read_import
from eve.state import AppState
from tests.conftest import login

AGENT = Path(__file__).resolve().parents[2] / "sandbox" / "agent.py"
CTX = ToolContext(actor="trung", user_id=1, conversation_id="c1")


# ------------------------------------------------------------------------- the agent
@pytest.fixture(scope="module")
def agent() -> Iterator[SandboxClient]:
    if not AGENT.is_file():
        pytest.skip("sandbox/ is not in this checkout")
    # Its own folder in /tmp: as root the agent runs as "nobody", who cannot enter pytest's.
    base = Path(tempfile.mkdtemp(prefix="eve-sbx-"))
    os.chmod(base, 0o777)  # noqa: S103  # the test agent runs as another user
    sock = base / "agent.sock"
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "SANDBOX_SOCKET": str(sock),
        "SANDBOX_SCRATCH": str(base / "scratch"),
        "SANDBOX_SLOTS": "2",
        "SANDBOX_MAX_TIMEOUT": "30",
    }
    kwargs: dict[str, Any] = {}
    if os.getuid() == 0:  # the test mode never runs as root: use "nobody"
        kwargs = {"user": 65534, "group": 65534, "extra_groups": []}
    proc = subprocess.Popen(  # noqa: S603
        [sys.executable, "-I", str(AGENT), "serve", "--insecure-same-uid"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        **kwargs,
    )
    for _ in range(100):
        if sock.exists():
            break
        time.sleep(0.05)
    else:
        proc.kill()
        pytest.fail("the sandbox agent did not start: " + proc.stdout.read().decode())  # type: ignore[union-attr]
    yield SandboxClient(sock, max_timeout=30)
    proc.terminate()
    proc.wait(timeout=10)
    shutil.rmtree(base, ignore_errors=True)


def test_agent_refuses_test_mode_as_root_and_real_mode_as_user() -> None:
    if not AGENT.is_file():
        pytest.skip("sandbox/ is not in this checkout")
    args = ["--insecure-same-uid"] if os.getuid() == 0 else []
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(AGENT), "serve", *args],
        capture_output=True,
        timeout=20,
        check=False,
        env={"PATH": "/usr/bin:/bin", "SANDBOX_SOCKET": "/nonexistent/x.sock"},
    )
    assert done.returncode == 2


def test_status_and_a_missing_sandbox(agent: SandboxClient, tmp_path: Path) -> None:
    status = agent.status()
    assert status.ok
    assert status.slots == 2
    assert status.python
    missing = SandboxClient(tmp_path / "none.sock").status()
    assert not missing.ok
    assert "chưa chạy" in missing.detail
    with pytest.raises(SandboxError):
        SandboxClient(tmp_path / "none.sock").run(SandboxJob(argv=["true"]))


def test_a_command_gets_its_input_exit_code_and_output_tail(
    agent: SandboxClient, tmp_path: Path
) -> None:
    project = tmp_path / "p"
    (project / "sub").mkdir(parents=True)
    (project / "a.py").write_text("import sys\nprint('x' * 9000)\nsys.exit(3)\n")
    (project / "sub" / "b.txt").write_text("bé")
    (project / ".git").mkdir()
    (project / ".git" / "config").write_text("secret")
    os.symlink("/etc/passwd", project / "link")
    result = agent.run(
        SandboxJob(argv=["python3", "a.py"], inputs={"p": project}, cwd="src/p", tail=500)
    )
    assert result.exit_code == 3
    assert not result.timed_out
    assert not result.passed
    assert len(result.output) == 500
    assert result.truncated
    listing = agent.run(
        SandboxJob(argv=["sh", "-c", "find . | sort; env | sort"], inputs={"p": project})
    )
    assert "./p/sub/b.txt" in listing.output
    assert ".git" not in listing.output
    assert "link" not in listing.output
    assert "HOME=" in listing.output
    assert "EVE_" not in listing.output


def test_timeout_kills_the_whole_group(agent: SandboxClient) -> None:
    started = time.monotonic()
    result = agent.run(SandboxJob(argv=["sh", "-c", "sleep 60 & sleep 60"], timeout=2))
    assert result.timed_out
    assert time.monotonic() - started < 20


def test_files_come_back_only_from_the_job_and_never_through_links(
    agent: SandboxClient,
) -> None:
    script = (
        "echo hi > ../work/out.txt; ln -s /etc/hostname ../work/l; "
        "head -c 3000000 /dev/zero > ../work/big"
    )
    result = agent.run(
        SandboxJob(
            argv=["sh", "-c", script],
            collect=["work/out.txt", "work/l", "work/big", "work/none"],
        )
    )
    assert result.files == {"work/out.txt": b"hi\n"}
    assert set(result.file_errors) == {"work/l", "work/big", "work/none"}


def test_bad_requests_are_refused(agent: SandboxClient) -> None:
    for job in (
        SandboxJob(argv=["true"], cwd="../x"),
        SandboxJob(argv=["true"], env={"LD_PRELOAD": "x"}),
        SandboxJob(argv=["true"], collect=["/etc/passwd"]),
        SandboxJob(argv=["true"], timeout=9999, tail=10),
    ):
        with pytest.raises(SandboxError):
            agent.run(job)
    # A raw archive that tries to leave the job folder.
    data = io.BytesIO()
    import tarfile

    with tarfile.open(fileobj=data, mode="w") as tar:
        info = tarfile.TarInfo("../evil")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    raw = data.getvalue()
    with socket.socket(socket.AF_UNIX) as sock:
        sock.connect(str(agent.socket_path))
        header = {"op": "run", "argv": ["true"], "timeout": 5, "tar_bytes": len(raw)}
        sock.sendall(json.dumps(header).encode() + b"\n" + raw)
        reply = json.loads(sock.makefile("rb").readline())
    assert reply["ok"] is False
    assert "outside" in reply["error"]


def test_the_job_folder_is_removed_afterwards(agent: SandboxClient) -> None:
    agent.run(SandboxJob(argv=["sh", "-c", "mkdir -p ../work/d && chmod 000 ../work/d"]))
    scratch = agent.socket_path.parent / "scratch"
    assert all(not any(slot.iterdir()) for slot in scratch.iterdir())


def test_archive_refuses_bad_names_and_size(tmp_path: Path) -> None:
    with pytest.raises(SandboxError):
        build_archive(SandboxJob(argv=["true"], inputs={"../x": b"1"}))
    (tmp_path / "f").write_bytes(b"x" * 100)
    with pytest.raises(SandboxError):
        build_archive(SandboxJob(argv=["true"], inputs={"d": tmp_path}), limit=50)


def test_archive_leaves_secret_files_out(tmp_path: Path) -> None:
    """Security review 2F, finding 6: `cat .env` in the sandbox must not show what
    eve_audit_read refuses to read."""
    import tarfile

    code = tmp_path / "code"
    (code / "cfg").mkdir(parents=True)
    (code / ".env").write_text("TOKEN=real")
    (code / "cfg" / "id_rsa").write_text("-----BEGIN OPENSSH PRIVATE KEY-----")
    (code / "main.py").write_text("print(1)")
    spool = build_archive(SandboxJob(argv=["true"], inputs={"target": code}))
    spool.seek(0)
    with tarfile.open(fileobj=spool) as tar:
        names = tar.getnames()
    assert "target/main.py" in names
    assert "target/.env" not in names
    assert "target/cfg/id_rsa" not in names


def test_audit_reports_taint_the_chat_that_reads_them() -> None:
    """Security review 2F, finding 4: reports are written from code the model read."""
    from eve.tools.brain import is_untrusted

    assert is_untrusted("exports/security-audit/app/run-1/REPORT.md", {})
    assert not is_untrusted("exports/other/REPORT.md", {})


# ---------------------------------------------------------------- skills with scripts
@pytest.fixture
def brain(tmp_path: Path) -> BrainStore:
    store = BrainStore(tmp_path / "vault")
    store.init()
    return store


def test_security_audit_ships_as_a_system_skill_with_its_files(brain: BrainStore) -> None:
    skills = SkillStore(brain)
    skill = skills.get("security-audit")
    assert skill.readonly
    assert skill.enabled
    assert {"validate-findings.cjs", "report-schema.json", "HUNTING.md"} <= set(skill.references)
    assert "LICENSE.txt" in skill.references
    assert "Cloudflare" in skills.reference("security-audit", "LICENSE.txt")
    assert skills.folder("security-audit").name == "security-audit"
    assert "## Chạy trong Eve" in skill.body
    assert "# Security Audit" in skill.body


def test_an_imported_skill_keeps_its_scripts(brain: BrainStore) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("dem/SKILL.md", "---\nname: Đếm\ndescription: Đếm dòng.\n---\nChạy.")
        archive.writestr("dem/scripts/count.py", "print(len(open('x').readlines()))")
    found = read_import(buffer.getvalue(), "dem.zip")
    skills = SkillStore(brain)
    skills.import_skill(
        "dem",
        name=found["name"],
        description=found["description"],
        body=found["body"],
        group="Chung",
        references=found["references"],
        actor="trung",
    )
    assert skills.get("dem").references == ("scripts/count.py",)
    assert "readlines" in skills.reference("dem", "scripts/count.py")
    assert b"scripts/count.py" in skills.export("dem")


def test_sandbox_tool_runs_a_skill_script(agent: SandboxClient, brain: BrainStore) -> None:
    skills = SkillStore(brain)
    brain.write_many(
        {
            "skills/dem/SKILL.md": "---\nname: Đếm\ndescription: Đếm dòng.\n---\nChạy.\n",
            "skills/dem/scripts/count.py": "import sys\nprint(len(open(sys.argv[1]).read()))\n",
        },
        message="t",
        notes_only=False,
    )
    tools = SandboxTools(
        agent,
        skills=skills,
        workspaces=AuditWorkspaces(brain.root.parent / "a"),
        brain=brain,
        max_timeout=30,
    )
    out = tools.run(
        {
            "argv": ["python3", "skill/scripts/count.py", "files/in.txt"],
            "skill": "dem",
            "files": {"in.txt": "12345"},
        },
        CTX,
    )
    assert "Mã thoát 0" in out
    assert "\n5" in out
    for bad in (
        {},
        {"command": "true", "skill": "khong-co"},
        {"command": "true", "files": {"../x": "1"}},
        {"command": "true", "cwd": "/etc"},
        {"command": "true", "keep": ["../../x"]},
        {"command": "true", "run": "notes/x"},
    ):
        with pytest.raises(ToolError):
            tools.run(bad, CTX)
    assert tools.tool().untrusted_output


# ------------------------------------------------------------------ audit workspaces
def _zip(entries: dict[str, bytes | str], links: dict[str, str] | None = None) -> io.BytesIO:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
        for name, target in (links or {}).items():
            info = zipfile.ZipInfo(name)
            info.external_attr = 0o120777 << 16
            archive.writestr(info, target)
    buffer.seek(0)
    return buffer


@pytest.fixture
def workspaces(tmp_path: Path) -> AuditWorkspaces:
    return AuditWorkspaces(tmp_path / "audit")


def test_upload_unpacks_strictly(workspaces: AuditWorkspaces) -> None:
    ws, _ = workspaces.create(
        _zip(
            {
                "app-main/src/main.py": "import os\nTOKEN = os.environ['X']\n",
                "app-main/.env": "API_KEY=real",
                "app-main/README.md": "hi",
            },
            links={"app-main/link": "/etc/passwd"},
        ),
        "app-main.zip",
    )
    assert ws.files == 3
    assert ws.name == "app-main.zip"
    assert (ws.code / "src" / "main.py").is_file()  # the shared top folder is dropped
    assert not (ws.code / "link").exists()
    tree = workspaces.tree(ws.id)
    assert ".env [tệp bí mật: không đọc]" in tree
    assert "src/" in tree
    with pytest.raises(WorkspaceError):
        workspaces.read(ws.id, ".env")
    assert "     2  TOKEN" in workspaces.read(ws.id, "src/main.py")
    assert "src/main.py:2:" in workspaces.grep(ws.id, "environ")
    assert "real" not in workspaces.grep(ws.id, "API_KEY")
    for bad in ("../x", "/etc/passwd", "src/../../x"):
        with pytest.raises(WorkspaceError):
            workspaces.read(ws.id, bad)
    # Bảng 2F A6: a regex, run in a child process with a time limit.
    assert "src/main.py:2:" in workspaces.grep(ws.id, r"os\.environ\[")
    with pytest.raises(WorkspaceError):
        workspaces.grep(ws.id, "(a+)+$")
    assert repo_name(ws.name) == "app-main"


def test_a_slow_regex_is_stopped_not_the_server(
    workspaces: AuditWorkspaces, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bảng 2F A6 + security review finding 5: catastrophic backtracking runs out of process."""
    import eve.audit.workspace as wsmod

    monkeypatch.setattr(wsmod, "GREP_SECONDS", 1)
    ws, _ = workspaces.create(_zip({"min.js": "x" * 900 + "\n"}), "min.zip")
    started = time.monotonic()
    with pytest.raises(WorkspaceError, match="took over 1 seconds"):
        workspaces.grep(ws.id, "(x|x)*y")
    assert time.monotonic() - started < 5


def test_delegate_model_setting(workspaces: AuditWorkspaces) -> None:
    """Bảng 2F A4: the owner may pick a Model for the delegated roles."""
    assert workspaces.settings() == {"provider": None, "model": None}
    workspaces.save_settings("anthropic", "claude-sonnet-5-5")
    assert workspaces.settings() == {"provider": "anthropic", "model": "claude-sonnet-5-5"}
    workspaces.save_settings(None, None)
    assert workspaces.settings() == {"provider": None, "model": None}
    with pytest.raises(WorkspaceError):
        workspaces.save_settings("bad id!", None)


def test_upload_refuses_escapes_bombs_and_non_zip(workspaces: AuditWorkspaces) -> None:
    with pytest.raises(WorkspaceError):
        workspaces.create(_zip({"../evil.py": "x"}), "a.zip")
    with pytest.raises(WorkspaceError):
        workspaces.create(_zip({"a/b": "x"}), "a.tar")
    with pytest.raises(WorkspaceError):
        workspaces.create(io.BytesIO(b"not a zip"), "a.zip")
    with pytest.raises(WorkspaceError):
        workspaces.create(_zip({"big.txt": "0" * (3 * 1024 * 1024)}), "bomb.zip")
    assert workspaces.all() == []
    assert not any(p.name.startswith(".up-") for p in workspaces.root.iterdir())


def test_workspaces_expire_and_are_capped(workspaces: AuditWorkspaces) -> None:
    first, _ = workspaces.create(_zip({"a.py": "1"}), "a.zip")
    meta = first.root / "meta.json"
    data = json.loads(meta.read_text())
    data["expires"] = int(time.time()) - 1
    meta.write_text(json.dumps(data))
    assert workspaces.all() == []
    assert not first.root.exists()
    for n in range(5):
        workspaces.create(_zip({"a.py": "1"}), f"a{n}.zip")
    # Bảng 2F A2: the sixth upload removes the oldest, once it is unpacked.
    with pytest.raises(WorkspaceError):
        workspaces.create(io.BytesIO(b"not a zip"), "bad.zip")
    assert len(workspaces.all()) == 5
    newest, removed = workspaces.create(_zip({"a.py": "1"}), "a6.zip")
    assert removed == ["a0.zip"]
    assert [w.name for w in workspaces.all()] == ["a6.zip", "a4.zip", "a3.zip", "a2.zip", "a1.zip"]
    workspaces.delete(newest.id)
    assert len(workspaces.all()) == 4


# ---------------------------------------------------------------------- report tools
def test_report_folder_and_validators(
    agent: SandboxClient, brain: BrainStore, workspaces: AuditWorkspaces
) -> None:
    ws, _ = workspaces.create(_zip({"app/x.py": "print(1)"}), "app.zip")
    tools = AuditTools(
        workspaces,
        brain,
        SkillStore(brain),
        agent,
        background=lambda: None,
        registry=None,
        max_tokens=lambda: 1000,
    )
    started = tools.report({"action": "start_run", "workspace": ws.id}, CTX)
    assert isinstance(started, Receipt)
    assert "exports/security-audit/app/run-1" in started.text
    again = tools.report({"action": "start_run", "workspace": ws.id}, CTX)
    assert isinstance(again, Receipt)
    assert "run-2" in again.text
    assert "run-1" in again.text
    run = "exports/security-audit/app/run-1"
    with pytest.raises(ToolError):
        tools.report({"action": "write", "run": run, "file": "../x.md", "content": "x"}, CTX)
    with pytest.raises(ToolError):
        tools.report({"action": "write", "run": run, "file": "evil.sh", "content": "x"}, CTX)
    with pytest.raises(ToolError):
        tools.report({"action": "write", "run": run, "file": "findings.json", "content": "{"}, CTX)
    wrote = tools.report(
        {"action": "write", "run": run, "file": "findings.json", "content": "[]"}, CTX
    )
    assert isinstance(wrote, Receipt)
    assert wrote.undo
    assert "findings.json" in str(tools.report({"action": "read", "run": run}, CTX))
    if shutil.which("node") is None:
        pytest.skip("node is not installed here")
    status = agent.status()
    if not status.node:
        pytest.skip("node is not reachable from the sandbox agent")
    checked = str(tools.report({"action": "validate", "run": run}, CTX))
    assert "findings.json: " in checked
    assert "coverage-ledger.json: chưa có tệp." in checked
    done = tools.report(
        {"action": "finish", "run": run, "workspace": ws.id, "delete_workspace": True}, CTX
    )
    assert "removed" in str(done)
    assert workspaces.all() == []


def test_agent_files_only() -> None:
    assert _check_file("agents/hunter-1/artifacts/poc.txt")
    assert _check_file("REPORT.md") == "REPORT.md"
    for bad in ("agents/Hunter/artifacts/x", "agents/h/scratch/x", "../REPORT.md", "x.md"):
        with pytest.raises(ToolError):
            _check_file(bad)


def test_delegate_needs_tools_on(brain: BrainStore, workspaces: AuditWorkspaces) -> None:
    tools = AuditTools(
        workspaces,
        brain,
        SkillStore(brain),
        SandboxClient(Path("/none")),
        background=lambda: None,
        registry=None,
        max_tokens=lambda: 1000,
    )
    with pytest.raises(ToolError):
        asyncio.run(tools.delegate({"role": "research", "workspace": "x", "prompt": "p"}, CTX))


# ------------------------------------------------------------------------------ routes
def test_routes_upload_list_delete_owner_only(
    app_and_state: tuple[object, AppState], owner_secret: str, client: TestClient
) -> None:
    _, state = app_and_state
    assert client.get("/api/audit/workspaces").status_code == 401
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    empty = client.get("/api/audit/workspaces").json()
    assert empty["workspaces"] == []
    assert empty["keep_days"] == 7
    assert empty["delegate"] == {"provider": None, "model": None}
    picked = client.put("/api/audit/settings", json={"provider": "ollama", "model": "qwen3:8b"})
    assert picked.json() == {"provider": "ollama", "model": "qwen3:8b"}
    assert client.get("/api/audit/workspaces").json()["delegate"]["provider"] == "ollama"
    assert client.put("/api/audit/settings", json={"provider": "a b"}).status_code == 400
    data = _zip({"repo/app.py": "print(1)"}).getvalue()
    made = client.post("/api/audit/workspaces?name=repo.zip", content=data)
    assert made.status_code == 201, made.text
    assert made.json()["removed"] == []
    ws_id = made.json()["id"]
    assert [w["id"] for w in client.get("/api/audit/workspaces").json()["workspaces"]] == [ws_id]
    state.settings.audit_max_upload_mb = 1
    big = client.post("/api/audit/workspaces?name=big.zip", content=b"0" * (2 * 1024 * 1024))
    assert big.status_code == 413
    assert client.post("/api/audit/workspaces?name=x.zip", content=b"nope").status_code == 400
    assert client.delete(f"/api/audit/workspaces/{ws_id}").status_code == 204
    assert client.delete(f"/api/audit/workspaces/{ws_id}").status_code == 404
    status = client.get("/api/sandbox/status").json()
    assert status["ok"] is False
    assert status["network"] is False
