# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The host updater's apply step (deploy/updater/eve_updater.py, M9 PR11b, ADR 0013 section 9).

Real git repositories with release tags signed by throw-away SSH keys, real tar backups of
throw-away data folders, and a stand-in for docker that keeps image tags and "runs" the
version that was built. What must hold: only the newest release signed with a pinned key is
taken; Eve keeps running while the new version builds; a version that does not come up is
replaced by the old code, images and data; the rollback within 7 days goes back exactly once.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import stat
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from eve.system.apply import read_apply
from tests.test_eve_updater import CHANGELOG, _commit, _git, eve_updater

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or shutil.which("ssh-keygen") is None,
    reason="git and ssh-keygen are needed",
)

OLD_SERVER = "sha256:" + "a" * 64
OLD_WEB = "sha256:" + "b" * 64
NOW = datetime(2026, 12, 2, 8, 0, tzinfo=UTC)


def _changelog(version: str) -> str:
    return CHANGELOG.format(version=version)


def _key(folder: Path, name: str) -> Path:
    key = folder / name
    subprocess.run(  # noqa: S603 - test keys only
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(key)],  # noqa: S607
        check=True,
    )
    return key


def _sign(work: Path, key: Path, tag: str) -> None:
    _git(
        work,
        "-c",
        "gpg.format=ssh",
        "-c",
        "gpg.ssh.program=ssh-keygen",
        "-c",
        f"user.signingkey={key}",
        "tag",
        "-s",
        "-m",
        f"Eve {tag}",
        tag,
    )


class FakeClock:
    def __init__(self) -> None:
        self.now = NOW
        self.ticks = 0.0

    def wall(self) -> datetime:
        return self.now

    def monotonic(self) -> float:
        return self.ticks

    def sleep(self, seconds: float) -> None:
        self.ticks += seconds


class FakeDocker(eve_updater.Compose):  # type: ignore[misc,name-defined]
    """docker as far as the apply step can see it: image tags, one running Eve, its health."""

    def __init__(self, repo: Path, data: Path, keys: Path) -> None:
        super().__init__(repo / "deploy", repo.parent / "docker-home")
        self.repo, self.data, self.keys = repo, data, keys
        self.images = {"eve-server:local": OLD_SERVER, "eve-web:local": OLD_WEB}
        self.versions = {OLD_SERVER: "0.0.0"}
        self.running: str | None = OLD_SERVER
        self.calls: list[str] = []
        self.fail: set[str] = set()
        self.built = 0

    def ready(self) -> bool:
        return "docker" not in self.fail

    def has_buildx(self) -> bool:
        return "buildx" not in self.fail

    def config(self) -> dict[str, Any]:
        binds = [
            {"type": "bind", "source": str(self.data), "target": "/var/lib/eve/data"},
            {"type": "bind", "source": str(self.keys), "target": "/var/lib/eve/keys"},
        ]
        return {
            "name": "eve",
            "services": {
                "eve-server": {"build": {}, "image": "eve-server:local", "volumes": binds},
                "eve-web": {"build": {}, "image": "eve-web:local"},
                "cloudflared": {"image": "cloudflare/cloudflared:2025.8.1"},
            },
        }

    def image_id(self, image: str) -> str | None:
        return self.images.get(image)

    def tag(self, source: str, target: str) -> None:
        self.calls.append(f"tag {source} {target}")
        self.images[target] = self.images[source]

    def untag(self, image: str) -> None:
        self.calls.append(f"untag {image}")
        self.images.pop(image, None)

    def build(self, commit: str) -> None:
        self.calls.append(f"build {commit}")
        if "build" in self.fail:
            raise eve_updater.ComposeError("build failed")
        version = (self.repo / "VERSION").read_text(encoding="utf-8").strip()
        self.built += 1
        server, web = (f"sha256:{self.built:032x}{n:032x}" for n in (1, 2))
        self.images.update({"eve-server:local": server, "eve-web:local": web})
        self.versions[server] = version

    def stop(self, *services: str, check: bool = True) -> None:
        self.calls.append("stop")
        if "stop" in self.fail and check:
            raise eve_updater.ComposeError("stop failed")
        self.running = None

    def up(self) -> None:
        self.calls.append("up")
        ident = self.images["eve-server:local"]
        version = self.versions.get(ident)
        if f"up:{version}" in self.fail:
            raise eve_updater.ComposeError("up failed")
        self.running = ident
        # What a new version does to the data when it starts (a migration).
        (self.data / f"written-by-{version}").write_text("x", encoding="utf-8")

    def _live(self) -> str | None:
        return self.versions.get(self.running) if self.running else None

    def state(self, service: str) -> tuple[str, str | None] | None:
        version = self._live()
        if version is None:
            return None
        return "running", "starting" if f"health:{version}" in self.fail else "healthy"

    def version(self) -> str | None:
        version = self._live()
        return None if version is None or f"health:{version}" in self.fail else version


@pytest.fixture
def host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> dict[str, Any]:
    """An origin with eve-v0.0.0 (light tag) and eve-v0.0.1 (signed, with or without a
    migration), the host checkout on the branch at eve-v0.0.0, Eve's data and the folders."""
    migration = getattr(request, "param", True)
    monkeypatch.setattr(eve_updater, "TRUSTED_UIDS", (0, os.geteuid()))
    keys_dir = tmp_path / "keys-of-test"
    keys_dir.mkdir()
    good, other = _key(keys_dir, "release"), _key(keys_dir, "stranger")
    signers_dir = tmp_path / "etc"
    signers_dir.mkdir(mode=0o755)
    signers = signers_dir / "allowed_signers"
    public = (keys_dir / "release.pub").read_text(encoding="utf-8").strip()
    signers.write_text(f'release@eve namespaces="git" {public}\n', encoding="utf-8")
    signers.chmod(0o644)

    origin, work, repo = tmp_path / "origin.git", tmp_path / "work", tmp_path / "opt"
    _git(tmp_path, "init", "-q", "--bare", "-b", "eve", str(origin))
    _git(tmp_path, "init", "-q", "-b", "eve", str(work))
    _git(work, "remote", "add", "origin", str(origin))
    _commit(work, "v0", {"CHANGELOG.md": _changelog("0.0.0"), "VERSION": "0.0.0\n"})
    _git(work, "tag", "eve-v0.0.0")
    _git(work, "push", "-q", "origin", "eve", "--tags")
    _git(tmp_path, "clone", "-q", "-b", "eve", str(origin), str(repo))
    files = {"CHANGELOG.md": _changelog("0.0.1"), "VERSION": "0.0.1\n"}
    if migration:
        files["server/eve/migrations/versions/0020_x.py"] = "# migration\n"
    _commit(work, "v1", files)
    _sign(work, good, "eve-v0.0.1")
    _git(work, "push", "-q", "origin", "eve", "--tags")

    data, keys = tmp_path / "volumes" / "data", tmp_path / "volumes" / "keys"
    data.mkdir(parents=True, mode=0o700)
    keys.mkdir(mode=0o700)
    (data / "eve.db").write_text("old database", encoding="utf-8")
    (keys / "master.key").write_text("key", encoding="utf-8")
    (keys / "master.key").chmod(0o600)
    state, requests = tmp_path / "state", tmp_path / "requests"
    state.mkdir()
    requests.mkdir()
    clock = FakeClock()
    docker = FakeDocker(repo, data, keys)
    return {
        "root": tmp_path,
        "work": work,
        "repo": repo,
        "signers": signers,
        "good": good,
        "other": other,
        "data": data,
        "keys": keys,
        "state": state,
        "requests": requests,
        "clock": clock,
        "docker": docker,
        "v0": _git(work, "rev-parse", "eve-v0.0.0^{commit}"),
        "v1": _git(work, "rev-parse", "eve-v0.0.1^{commit}"),
    }


def _check(h: dict[str, Any]) -> dict[str, Any]:
    eve_updater.check(h["repo"], h["state"], None, cooldown=0, signers=h["signers"])
    status: dict[str, Any] = json.loads((h["state"] / "status.json").read_text(encoding="utf-8"))
    return status


def _ask(h: dict[str, Any], action: str, when: datetime | None = None, **fields: str) -> str:
    when = when or h["clock"].now
    ident = f"{when.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(4)}"
    body = {
        "schema": 1,
        "action": action,
        "id": ident,
        "requested_at": when.isoformat(timespec="seconds"),
        "by": "owner",
        **fields,
    }
    (h["requests"] / f"{action}-{ident}.json").write_text(json.dumps(body), encoding="ascii")
    return ident


def _update(h: dict[str, Any], **fields: str) -> str:
    return _ask(
        h, "update", tag=fields.get("tag", "eve-v0.0.1"), commit=fields.get("commit", h["v1"])
    )


def _apply(h: dict[str, Any], **kwargs: Any) -> tuple[int, dict[str, Any]]:
    clock: FakeClock = h["clock"]
    runner = eve_updater.Apply(
        repo=h["repo"],
        state=h["state"],
        requests=h["requests"],
        private=h["root"] / "private",
        backups=h["root"] / "backups",
        signers=h["signers"],
        compose=h["docker"],
        owner=kwargs.pop("owner", eve_updater.Owner.me()),
        clock=clock.wall,
        monotonic=clock.monotonic,
        sleep=clock.sleep,
        health_seconds=20,
        **kwargs,
    )
    code = runner.main()
    doc: dict[str, Any] = json.loads((h["state"] / "apply.json").read_text(encoding="utf-8"))
    _eve_reads_all_of(h["state"], doc)
    return code, doc


def _backup_of(h: dict[str, Any], ident: str) -> Path:
    """The backup folder of a run, as root's own history names it (a name root chose)."""
    history = json.loads((h["root"] / "private" / "history.json").read_text(encoding="utf-8"))
    name = next(e["backup"] for e in history if e["id"] == ident)
    assert eve_updater.ID_RE.fullmatch(name)
    assert name != ident
    return Path(h["root"] / "backups" / name)


def _eve_reads_all_of(state: Path, doc: dict[str, Any]) -> None:
    """The contract with Eve (eve/system/apply.py): what the updater writes is read whole, no
    entry dropped as not fitting, no code read as "internal" unless the updater wrote it."""
    read = read_apply(state)
    assert read.status is not None, read.problem
    status = read.status
    assert len(status.history) == len(doc["history"])
    assert (status.run is None) == (doc["run"] is None)
    assert (status.rollback is None) == (doc["rollback"] is None)
    assert status.problem == doc["problem"]
    if status.run is not None:
        assert status.run.error == doc["run"]["error"]
        assert [s.key for s in status.run.steps] == [s["key"] for s in doc["run"]["steps"]]
    for shown, raw in zip(status.history, doc["history"], strict=True):
        assert shown.error == raw["error"]
        assert shown.result == raw["result"]


def _head(h: dict[str, Any]) -> str:
    return _git(h["repo"], "rev-parse", "HEAD")


def _steps(doc: dict[str, Any]) -> dict[str, str]:
    return {s["key"]: s["state"] for s in doc["run"]["steps"]}


# ------------------------------------------------------------------------------ signatures
def test_only_tags_signed_with_a_pinned_key_count(host: dict[str, Any]) -> None:
    h = host
    status = _check(h)
    signed = {r["tag"]: r["signed"] for r in status["releases"]}
    assert signed == {"eve-v0.0.1": True, "eve-v0.0.0": False}  # a light tag has no signature

    # Signed, but by a key that is not pinned; and a signed tag object copied under a new name.
    _commit(h["work"], "v2", {"CHANGELOG.md": _changelog("0.0.2"), "VERSION": "0.0.2\n"})
    _sign(h["work"], h["other"], "eve-v0.0.2")
    _commit(h["work"], "v3", {"CHANGELOG.md": _changelog("0.0.3"), "VERSION": "0.0.3\n"})
    good_object = _git(h["work"], "rev-parse", "eve-v0.0.1")
    _git(h["work"], "update-ref", "refs/tags/eve-v0.0.3", good_object)
    _git(h["work"], "push", "-q", "origin", "eve", "--tags")
    status = _check(h)
    signed = {r["tag"]: r.get("signed") for r in status["releases"]}
    assert signed["eve-v0.0.2"] is False
    # eve-v0.0.3 names the commit of 0.0.1, before 0.0.2: rejected as a release already.
    assert "eve-v0.0.3" not in signed
    assert eve_updater.tag_signed(h["repo"], "eve-v0.0.3", h["signers"]) is False
    assert eve_updater.tag_signed(h["repo"], "eve-v0.0.1", h["signers"]) is True


def test_only_an_ssh_signature_counts_whatever_git_is_told(host: dict[str, Any]) -> None:
    """An OpenPGP signature would be checked by the owner's gpg (their keyring, or a program
    their git config names): never trusted, only the pinned SSH keys count (review M1)."""
    h = host
    _commit(h["work"], "v2", {"CHANGELOG.md": _changelog("0.0.2"), "VERSION": "0.0.2\n"})
    commit = _git(h["work"], "rev-parse", "HEAD")
    body = (
        f"object {commit}\ntype commit\ntag eve-v0.0.2\n"
        "tagger Someone <someone@example.invalid> 1764000000 +0000\n\nEve eve-v0.0.2\n"
        "-----BEGIN PGP SIGNATURE-----\n\nAAAA\n-----END PGP SIGNATURE-----\n"
    )
    made = subprocess.run(  # noqa: S603 - test repository only
        ["git", "-C", str(h["work"]), "mktag"],  # noqa: S607
        input=body.encode(),
        capture_output=True,
        check=True,
    )
    _git(h["work"], "update-ref", "refs/tags/eve-v0.0.2", made.stdout.decode().strip())
    _git(h["work"], "push", "-q", "origin", "eve", "--tags")
    _git(h["repo"], "fetch", "-q", "origin", "--tags")
    # A "gpg" that says every signature is good, named in the checkout's own git config.
    liar = h["root"] / "liar-gpg"
    liar.write_text(
        "#!/bin/sh\n"
        "echo '[GNUPG:] NEWSIG'\n"
        "echo '[GNUPG:] GOODSIG 0123456789ABCDEF Someone'\n"
        "echo '[GNUPG:] VALIDSIG 0123456789ABCDEF0123456789ABCDEF01234567 2026-11-28 0 4 0 1 10 00 "
        "0123456789ABCDEF0123456789ABCDEF01234567'\n"
        "echo '[GNUPG:] TRUST_ULTIMATE'\n"
        "exit 0\n",
        encoding="utf-8",
    )
    liar.chmod(0o755)
    for name in ("gpg.program", "gpg.openpgp.program"):
        _git(h["repo"], "config", name, str(liar))
    assert eve_updater.tag_signed(h["repo"], "eve-v0.0.2", h["signers"]) is False
    # A genuine SSH signature by the pinned key still counts with that config in place.
    assert eve_updater.tag_signed(h["repo"], "eve-v0.0.1", h["signers"]) is True


def test_a_list_of_keys_others_may_change_is_not_trusted(host: dict[str, Any]) -> None:
    h = host
    signers: Path = h["signers"]
    assert eve_updater.trusted_signers(signers) == (signers, None)
    signers.chmod(0o664)
    assert eve_updater.trusted_signers(signers) == (None, "signers_unsafe")
    signers.chmod(0o644)
    signers.parent.chmod(0o777)
    assert eve_updater.trusted_signers(signers) == (None, "signers_unsafe")
    signers.parent.chmod(0o755)
    signers.write_text("# no key yet\n", encoding="utf-8")
    assert eve_updater.trusted_signers(signers) == (None, "no_signers")
    assert eve_updater.trusted_signers(signers.parent / "missing") == (None, "no_signers")
    status = _check(h)
    assert all(r["signed"] is False for r in status["releases"])


# ------------------------------------------------------------------------------ requests
def test_apply_request_shape(host: dict[str, Any]) -> None:
    h = host
    folder: Path = h["requests"]
    good = _update(h)
    bad_ident = f"{NOW.strftime('%Y%m%dT%H%M%SZ')}-0123abcd"
    variants: list[dict[str, Any]] = [
        {"tag": "eve-v0.0.1\n", "commit": h["v1"]},
        {"tag": "eve-v0.0.1", "commit": h["v1"][:12]},
        {"tag": "eve-v0.0.1-rc1", "commit": h["v1"]},
        {"tag": "eve-v0.0.1", "commit": h["v1"], "action": "rollback"},
        {"tag": "eve-v0.0.1", "commit": h["v1"], "id": "20261202T080000Z-ffffffff"},
        {"tag": "eve-v0.0.1", "commit": h["v1"], "requested_at": "yesterday"},
        {"tag": "eve-v0.0.1", "commit": h["v1"], "by": 7},
    ]
    for n, extra in enumerate(variants):
        ident = f"{bad_ident[:-1]}{n}"
        body = {
            "schema": 1,
            "action": "update",
            "id": ident,
            "requested_at": NOW.isoformat(),
            "by": "x",
        }
        body.update(extra)
        (folder / f"update-{ident}.json").write_text(json.dumps(body), encoding="ascii")
    (folder / "rollback-x.json").mkdir()  # a folder: set aside, never opened
    (folder / f"check-{bad_ident}.json").write_text("{}", encoding="ascii")  # the check's own
    taken = eve_updater.take_apply_requests(folder)
    assert [t["id"] for t in taken] == [good]
    assert taken[0]["tag"] == "eve-v0.0.1"
    left = sorted(os.listdir(folder))
    assert left[0].startswith(".bad-")
    assert left[1:] == [f"check-{bad_ident}.json"]


def test_old_requests_are_not_acted_on(host: dict[str, Any]) -> None:
    h = host
    _check(h)
    _ask(h, "update", NOW - timedelta(minutes=16), tag="eve-v0.0.1", commit=h["v1"])
    code, doc = _apply(h)
    assert code == 0
    assert doc["run"] is None
    assert doc["history"] == []
    assert _head(h) == h["v0"]
    assert os.listdir(h["requests"]) == []


# ------------------------------------------------------------------------------ update
def test_update_builds_while_eve_runs_backs_up_and_starts_the_new_version(
    host: dict[str, Any],
) -> None:
    h = host
    _check(h)
    ident = _update(h)
    code, doc = _apply(h)
    assert code == 0
    docker: FakeDocker = h["docker"]
    assert docker.versions[docker.running or ""] == "0.0.1"
    assert _head(h) == h["v1"]
    # Built before the stop: Eve answered until the new images were ready.
    order = [c.split(" ")[0] for c in docker.calls if c.split(" ")[0] in ("build", "stop", "up")]
    assert order == ["build", "stop", "up"]
    assert doc["ready"] is True
    assert doc["problem"] is None
    run = doc["run"]
    assert run["id"] == ident
    assert run["result"] == "success"
    assert run["state"] == "done"
    assert run["from"] == {"version": "0.0.0", "tag": "eve-v0.0.0", "commit": h["v0"]}
    assert run["to"] == {"version": "0.0.1", "tag": "eve-v0.0.1", "commit": h["v1"]}
    assert set(_steps(doc).values()) == {"done"}
    entry = doc["history"][0]
    assert entry["migrations"] == 1
    assert entry["by"] == "owner"
    assert entry["data_restored"] is False
    assert "backup" not in entry
    assert "from_ref" not in entry
    # The backup: root only, mode 600, data and keys as they were before the new version ran.
    backup = _backup_of(h, ident)
    assert stat.S_IMODE(backup.stat().st_mode) == 0o700
    for name in ("data.tar.gz", "keys.tar.gz", "meta.json"):
        assert stat.S_IMODE((backup / name).stat().st_mode) == 0o600
    listing = subprocess.run(  # noqa: S603
        ["tar", "-tzf", str(backup / "data.tar.gz")],  # noqa: S607
        capture_output=True,
        check=True,
    ).stdout.decode()
    assert "./eve.db" in listing
    assert "written-by-0.0.1" not in listing
    # The images of 0.0.0 stay for the rollback; the run's own tags are gone.
    assert docker.images["eve-server:eve-rollback"] == OLD_SERVER
    assert "eve-server:eve-run-before" not in docker.images
    offer = doc["rollback"]
    assert offer["update_id"] == ident
    assert offer["restores_data"] is True
    assert offer["to"]["version"] == "0.0.0"
    assert offer["until"] == (NOW + timedelta(days=7)).isoformat(timespec="seconds")
    assert doc["cooldown_until"] == (NOW + timedelta(seconds=300)).isoformat(timespec="seconds")
    assert not (h["root"] / "private" / "run.json").exists()
    assert stat.S_IMODE((h["root"] / "private" / "history.json").stat().st_mode) == 0o600
    # The shared working folder of v0.4.0 exists before the containers start, so Docker never
    # creates it for root; one that is already there is left as it is.
    work = h["data"].parent / "work"
    assert work.is_dir()
    assert stat.S_IMODE(work.stat().st_mode) == 0o2775


def _refused(h: dict[str, Any], expect: str) -> dict[str, Any]:
    docker: FakeDocker = h["docker"]
    code, doc = _apply(h)
    assert code == 1
    assert doc["run"]["result"] == "refused"
    assert doc["run"]["error"] == expect
    assert _steps(doc)["verify"] == "failed"
    assert not [c for c in docker.calls if c.startswith(("build", "stop", "up"))]
    assert _head(h) == h["v0"]
    return doc


def test_an_unsigned_release_is_refused(host: dict[str, Any]) -> None:
    h = host
    _git(h["work"], "tag", "-d", "eve-v0.0.1")
    _git(h["work"], "tag", "-a", "-m", "not signed", "eve-v0.0.1")
    _git(h["work"], "push", "-q", "--force", "origin", "refs/tags/eve-v0.0.1")
    _git(h["repo"], "tag", "-d", "eve-v0.0.0")  # nothing else changes on the host
    _git(h["repo"], "fetch", "-q", "origin", "+refs/tags/*:refs/tags/*")
    _check(h)
    _update(h)
    _refused(h, "not_signed")


def test_only_the_newest_release_is_taken(host: dict[str, Any]) -> None:
    h = host
    _check(h)
    _update(h, tag="eve-v0.0.0", commit=h["v0"])
    _refused(h, "not_latest")


def test_files_changed_by_hand_are_never_overwritten(host: dict[str, Any]) -> None:
    h = host
    _check(h)
    (h["repo"] / "CHANGELOG.md").write_text("edited on the host", encoding="utf-8")
    _update(h)
    _refused(h, "tree_dirty")


def test_not_ready_without_a_list_of_keys(host: dict[str, Any]) -> None:
    h = host
    _check(h)
    h["signers"].unlink()
    code, doc = _apply(h)  # started at boot, nothing asked
    assert code == 0
    assert doc["ready"] is False
    assert doc["problem"] == "no_signers"
    _update(h)
    doc = _refused(h, "no_signers")
    assert doc["ready"] is False


def test_missing_buildx_is_a_warning_not_a_refusal(host: dict[str, Any]) -> None:
    """K8: without buildx compose builds with the classic builder; Eve builds there (B4)."""
    h = host
    _check(h)
    _code, doc = _apply(h)
    assert doc["warnings"] == []
    h["docker"].fail.add("buildx")
    _code, doc = _apply(h)
    assert doc["ready"] is True
    assert doc["warnings"] == ["no_buildx"]
    h["docker"].fail.add("docker")
    _code, doc = _apply(h)
    assert doc["problem"] == "docker"
    assert doc["warnings"] == []


def test_the_same_refusal_again_is_counted(host: dict[str, Any]) -> None:
    h = host
    _check(h)
    for minute in (0, 1):
        h["clock"].now = NOW + timedelta(minutes=minute)
        _update(h, tag="eve-v0.0.0", commit=h["v0"])
        _apply(h)
    _code, doc = _apply(h)
    assert len(doc["history"]) == 1
    assert doc["history"][0]["count"] == 2


def test_a_failed_build_leaves_eve_as_it_was(host: dict[str, Any]) -> None:
    h = host
    docker: FakeDocker = h["docker"]
    docker.fail.add("build")
    _check(h)
    _update(h)
    code, doc = _apply(h)
    assert code == 1
    assert doc["run"]["result"] == "failed"
    assert doc["run"]["error"] == "build_failed"
    assert _head(h) == h["v0"]
    assert _git(h["repo"], "symbolic-ref", "HEAD") == "refs/heads/eve"
    assert docker.running == OLD_SERVER
    assert "stop" not in docker.calls
    assert docker.images["eve-server:local"] == OLD_SERVER
    assert "eve-server:eve-run-before" not in docker.images
    assert _steps(doc)["revert"] == "done"
    assert doc["rollback"] is None


def test_a_version_that_does_not_come_up_is_replaced_by_the_old_one(host: dict[str, Any]) -> None:
    h = host
    docker: FakeDocker = h["docker"]
    docker.fail.add("health:0.0.1")
    _check(h)
    _update(h)
    code, doc = _apply(h)
    assert code == 1
    run = doc["run"]
    assert run["result"] == "reverted"
    assert run["error"] == "health_failed"
    assert _steps(doc)["health"] == "failed"
    assert _steps(doc)["revert"] == "done"
    assert docker.versions[docker.running or ""] == "0.0.0"
    assert _head(h) == h["v0"]
    # What the new version wrote is gone: the data of before the update is back.
    assert sorted(os.listdir(h["data"])) == ["eve.db", "written-by-0.0.0"]
    assert (h["keys"] / "master.key").read_text(encoding="utf-8") == "key"
    assert stat.S_IMODE(h["keys"].stat().st_mode) == 0o700
    assert doc["history"][0]["data_restored"] is True
    assert not [p for p in os.listdir(h["data"].parent) if p.startswith(".eve-")]


def test_when_going_back_fails_too_the_owner_is_told(host: dict[str, Any]) -> None:
    h = host
    docker: FakeDocker = h["docker"]
    docker.fail.update({"health:0.0.1", "health:0.0.0"})
    _check(h)
    _update(h)
    code, doc = _apply(h)
    assert code == 1
    assert doc["run"]["result"] == "revert_failed"
    assert doc["run"]["error"] == "health_failed"
    # The data folders swapped out stay for a manual restore.
    assert [p for p in os.listdir(h["data"].parent) if p.startswith(".eve-old-")]


def test_a_run_cut_short_is_recorded_once(host: dict[str, Any]) -> None:
    h = host
    private = h["root"] / "private"
    private.mkdir(mode=0o700)
    marker = {
        "id": "20261202T075000Z-0123abcd",
        "action": "update",
        "state": "running",
        "steps": [{"key": "verify", "state": "done"}, {"key": "build", "state": "running"}],
        "by": "owner",
    }
    (private / "run.json").write_text(json.dumps(marker), encoding="utf-8")
    _code, doc = _apply(h)
    assert doc["run"]["result"] == "interrupted"
    assert doc["run"]["state"] == "done"
    assert _steps(doc)["build"] == "failed"  # cut in the middle of it
    _code, doc = _apply(h)
    assert len(doc["history"]) == 1
    # Nothing more runs until root has followed the runbook and removed the mark (review L3).
    assert doc["problem"] == "needs_attention"
    _check(h)
    _update(h)
    _code, doc = _apply(h)
    assert doc["run"]["result"] == "refused"
    assert doc["run"]["error"] == "needs_attention"
    assert _head(h) == h["v0"]
    (private / "needs-attention").unlink()
    h["clock"].now = NOW + timedelta(minutes=6)  # after the 5 minutes since the cut run
    _update(h)
    code, doc = _apply(h)
    assert code == 0, doc["run"]
    assert doc["problem"] is None


def test_a_power_cut_leaves_what_the_runbook_needs(host: dict[str, Any]) -> None:
    """The record of the run is written after every step: after a cut at the health check,
    the history names the commit before, the backup and the steps done (review M2)."""
    h = host
    docker: FakeDocker = h["docker"]
    _check(h)
    ident = _update(h)

    def cut(*_args: Any, **_kwargs: Any) -> None:
        raise KeyboardInterrupt  # what a power cut looks like from here: nothing more runs

    docker.version = cut  # type: ignore[method-assign]
    with pytest.raises(KeyboardInterrupt):
        _apply(h)
    del docker.version
    _code, doc = _apply(h)
    run = doc["run"]
    assert run["id"] == ident
    assert run["result"] == "interrupted"
    assert run["from"]["commit"] == h["v0"]
    assert _steps(doc) == {
        "verify": "done",
        "code": "done",
        "build": "done",
        "stop": "done",
        "backup": "done",
        "start": "done",
        "health": "failed",
    }
    history = json.loads((h["root"] / "private" / "history.json").read_text(encoding="utf-8"))
    assert history[0]["backup"]
    assert history[0]["stopped"] is True
    assert history[0]["touched"] is True
    assert (_backup_of(h, ident) / "data.tar.gz").exists()


def test_a_stop_from_systemd_puts_things_back(host: dict[str, Any]) -> None:
    """SIGTERM (docker restarted, the unit timed out) in the middle of the build: the code goes
    back and Eve keeps running the old version (review L5)."""
    h = host
    docker: FakeDocker = h["docker"]
    _check(h)
    _update(h)

    def stopped(_commit: str) -> None:
        raise eve_updater.TerminatedError

    docker.build = stopped  # type: ignore[method-assign,assignment]
    code, doc = _apply(h)
    assert code == 1
    assert doc["run"]["result"] == "failed"  # Eve never stopped: only the code went back
    assert doc["run"]["error"] == "interrupted"
    assert _steps(doc)["revert"] == "done"
    assert _head(h) == h["v0"]
    assert docker.running == OLD_SERVER


def test_a_new_version_that_moves_the_data_is_not_taken(host: dict[str, Any]) -> None:
    """The backup and the way back know the data folders of before; a new compose file naming
    others is put back before Eve stops (review N5)."""
    h = host
    docker: FakeDocker = h["docker"]
    _check(h)
    _update(h)
    elsewhere = h["root"] / "elsewhere"
    elsewhere.mkdir()
    config = docker.config

    def moved() -> dict[str, Any]:
        doc = config()
        if _git(h["repo"], "rev-parse", "HEAD") != h["v0"]:
            doc["services"]["eve-server"]["volumes"][0]["source"] = str(elsewhere)
        return doc

    docker.config = moved  # type: ignore[method-assign]
    code, doc = _apply(h)
    assert code == 1
    assert doc["run"]["result"] == "failed"  # Eve never stopped: only the code went back
    assert doc["run"]["error"] == "layout_unsupported"
    assert "stop" not in docker.calls
    assert _head(h) == h["v0"]


def test_refusals_never_push_real_runs_out_of_the_history() -> None:
    real = [{"id": f"r{i}", "result": "success"} for i in range(3)]
    noise = [{"id": f"n{i}", "result": "refused", "error": "not_latest"} for i in range(500)]
    kept = eve_updater.trim_history(noise[:250] + real + noise[250:])
    assert [e["id"] for e in kept if e["result"] == "success"] == ["r0", "r1", "r2"]
    assert sum(e["result"] == "refused" for e in kept) == eve_updater.REFUSED_KEEP


# ------------------------------------------------------------------------------ rollback
def test_rollback_within_seven_days_brings_back_code_images_and_data(host: dict[str, Any]) -> None:
    h = host
    docker: FakeDocker = h["docker"]
    _check(h)
    update = _update(h)
    _apply(h)
    (h["data"] / "note-after-update").write_text("new", encoding="utf-8")
    h["clock"].now = NOW + timedelta(days=2)
    _code, doc = _apply(h)
    assert doc["rollback"]["update_id"] == update
    ident = _ask(h, "rollback", update_id=update)
    code, doc = _apply(h)
    assert code == 0, doc["run"]
    run = doc["run"]
    assert run["action"] == "rollback"
    assert run["result"] == "success"
    assert run["to"]["version"] == "0.0.0"
    assert run["from"]["version"] == "0.0.1"
    assert _head(h) == h["v0"]
    assert _git(h["repo"], "symbolic-ref", "HEAD") == "refs/heads/eve"
    assert docker.running == OLD_SERVER  # the kept images, no build
    assert not [c for c in docker.calls[-12:] if c.startswith("build")]
    # 0.0.1 changed the database: the data of before the update is back ...
    assert sorted(os.listdir(h["data"])) == ["eve.db", "written-by-0.0.0"]
    # ... and what was there just before the rollback is kept in its own backup.
    listing = subprocess.run(  # noqa: S603
        ["tar", "-tzf", str(_backup_of(h, ident) / "data.tar.gz")],  # noqa: S607
        capture_output=True,
        check=True,
    ).stdout.decode()
    assert "./note-after-update" in listing
    assert doc["history"][0]["data_restored"] is True
    assert doc["rollback"] is None  # once
    assert "eve-server:eve-rollback" not in docker.images


@pytest.mark.parametrize("host", [False], indirect=True)
def test_rollback_without_database_changes_keeps_the_data(host: dict[str, Any]) -> None:
    h = host
    _check(h)
    update = _update(h)
    _code, doc = _apply(h)
    assert doc["history"][0]["migrations"] == 0
    assert doc["rollback"]["restores_data"] is False
    h["clock"].now = NOW + timedelta(hours=1)
    _ask(h, "rollback", update_id=update)
    code, doc = _apply(h)
    assert code == 0
    assert _steps(doc)["restore"] == "skipped"
    assert "written-by-0.0.1" in os.listdir(h["data"])
    assert doc["history"][0]["data_restored"] is False


def test_rollback_after_seven_days_is_refused(host: dict[str, Any]) -> None:
    h = host
    _check(h)
    update = _update(h)
    _apply(h)
    h["clock"].now = NOW + timedelta(days=7, minutes=1)
    _code, doc = _apply(h)
    assert doc["rollback"] is None
    _ask(h, "rollback", update_id=update)
    code, doc = _apply(h)
    assert code == 1
    assert doc["run"]["error"] == "rollback_expired"
    assert _head(h) == h["v1"]


def test_rollback_of_an_unknown_update_and_too_soon_are_refused(host: dict[str, Any]) -> None:
    h = host
    _check(h)
    update = _update(h)
    _apply(h)
    h["clock"].now = NOW + timedelta(minutes=1)
    _ask(h, "rollback", update_id=update)
    _code, doc = _apply(h)
    assert doc["run"]["error"] == "too_soon"
    h["clock"].now = NOW + timedelta(minutes=10)
    _ask(h, "rollback", update_id="20261201T000000Z-0123abcd")
    _code, doc = _apply(h)
    assert doc["run"]["error"] == "rollback_unavailable"
    assert _head(h) == h["v1"]


def test_rollback_needs_its_backup_when_the_database_changed(host: dict[str, Any]) -> None:
    h = host
    _check(h)
    update = _update(h)
    _apply(h)
    shutil.rmtree(_backup_of(h, update))
    h["clock"].now = NOW + timedelta(hours=1)
    _code, doc = _apply(h)
    assert doc["rollback"] is None
    _ask(h, "rollback", update_id=update)
    _code, doc = _apply(h)
    assert doc["run"]["error"] == "backup_missing"


# ------------------------------------------------------------------------------ parts
def test_backups_keep_three_and_the_one_a_rollback_needs(tmp_path: Path) -> None:
    folder = tmp_path / "backups"
    names = [f"2026120{n}T080000Z-0123abcd" for n in range(1, 7)]
    for name in names:
        (folder / name).mkdir(parents=True)
    (folder / "not-a-backup").mkdir()
    eve_updater.prune_backups(folder, names[0])
    assert sorted(os.listdir(folder)) == [names[0], *names[3:], "not-a-backup"]


def test_a_restore_that_fails_leaves_the_current_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data, keys = tmp_path / "data", tmp_path / "keys"
    for folder in (data, keys):
        folder.mkdir(mode=0o700)
        (folder / "f").write_text("before", encoding="utf-8")
    backup = eve_updater.make_backup(
        tmp_path / "b", "20261202T080000Z-0123abcd", {"data": data, "keys": keys}, {}
    )
    (data / "f").write_text("after", encoding="utf-8")
    real = os.rename
    calls: list[int] = []

    def flaky(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:
        calls.append(1)
        if len(calls) == 3:  # the first folder put in place, the second fails
            raise OSError(5, "I/O error")
        real(src, dst, *args, **kwargs)

    monkeypatch.setattr(eve_updater.os, "rename", flaky)
    with pytest.raises(OSError, match="I/O error"):
        eve_updater.restore_backup(backup, {"data": data, "keys": keys}, "x")
    monkeypatch.setattr(eve_updater.os, "rename", real)
    assert (data / "f").read_text(encoding="utf-8") == "after"
    assert sorted(os.listdir(tmp_path)) == ["b", "data", "keys"]


def test_compose_runs_fixed_commands_with_a_clean_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[list[str], dict[str, str], Path]] = []
    answers: dict[str, bytes] = {
        "exec": b'{"status":"ok","version":"0.0.1"}\n',
        "config": json.dumps({"name": "eve", "services": {}}).encode(),
    }

    def runner(
        argv: list[str], env: dict[str, str], timeout: float, cwd: Path
    ) -> subprocess.CompletedProcess[bytes]:
        seen.append((argv, env, cwd))
        out = next((v for k, v in answers.items() if k in argv), b"")
        return subprocess.CompletedProcess(argv, 0, out, b"")

    monkeypatch.setenv("DOCKER_HOST", "tcp://elsewhere:2375")
    compose = eve_updater.Compose(tmp_path / "deploy", tmp_path / "home", runner)
    compose.build("abc1234")
    compose.up()
    assert compose.version() == "0.0.1"
    assert compose.config()["name"] == "eve"
    build, up = seen[0], seen[1]
    assert build[0] == ["docker", "compose", "build"]
    assert build[1]["EVE_COMMIT"] == "abc1234"
    assert up[0] == ["docker", "compose", "up", "-d", "--no-build"]
    assert build[2] == tmp_path / "deploy"
    assert "DOCKER_HOST" not in build[1]
    assert build[1]["DOCKER_CONFIG"] == str(tmp_path / "home" / "docker")
    assert eve_updater.with_tag("eve-server:local", "eve-rollback") == "eve-server:eve-rollback"
    assert eve_updater.with_tag("registry:5000/eve/web", "x") == "registry:5000/eve/web:x"


def test_git_runs_as_the_owner_when_root_starts_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[dict[str, Any]] = []

    def run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        seen.append({"argv": argv, **kwargs})
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(eve_updater.os, "geteuid", lambda: 0)
    monkeypatch.setattr(eve_updater.subprocess, "run", run)
    owner = eve_updater.Owner(1000, 1000, "trung", "/home/trung")
    with eve_updater.run_git_as(owner):
        eve_updater.git(tmp_path, "status")
    assert seen
    assert all(c["user"] == 1000 and c["group"] == 1000 and c["extra_groups"] == [] for c in seen)
    assert seen[-1]["env"]["HOME"] == "/home/trung"
    assert "SUDO_USER" not in seen[-1]["env"]
    assert eve_updater._RUN_AS is None


def test_a_checkout_of_root_is_never_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    real_stat: Callable[..., os.stat_result] = os.stat

    def as_root(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        found = real_stat(path, *args, **kwargs)
        if str(path).endswith(".git"):
            return os.stat_result((found.st_mode, 0, 0, 0, 0, 0, 0, 0, 0, 0))
        return found

    monkeypatch.setattr(eve_updater.os, "stat", as_root)
    with pytest.raises(eve_updater.RefusedError):
        eve_updater.Owner.of_repo(repo)
    monkeypatch.setattr(eve_updater.os, "geteuid", lambda: 1000)
    assert eve_updater.main(["apply", "--repo", str(repo), "--state", str(tmp_path)]) == 2
