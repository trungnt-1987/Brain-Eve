# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The updater installs its own new version after an update (v0.1.0, install-self)."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from tests.test_eve_updater import SCRIPT, _commit, _git, eve_updater
from tests.test_eve_updater_apply import _changelog, _key, _sign

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or shutil.which("ssh-keygen") is None,
    reason="git and ssh-keygen are needed",
)

CHECK = "deploy/systemd/eve-updater-check.service"
APPLY = "deploy/systemd/eve-updater-apply.service"
INSTALL = "deploy/systemd/eve-updater-install.service"
SCRIPT_PATH = "deploy/updater/eve_updater.py"
OLD_SCRIPT = "import sys\nsys.exit(0)  # v1\n"


def _unit(version: str) -> str:
    return f"[Service]\nUser=CHANGE_ME\nExecStart=/usr/bin/true /opt/brain-eve {version}\n"


@pytest.fixture
def self_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(eve_updater, "TRUSTED_UIDS", (0, os.geteuid()))
    keys_dir = tmp_path / "keys"
    keys_dir.mkdir()
    key = _key(keys_dir, "release")
    signers = tmp_path / "etc" / "allowed_signers"
    signers.parent.mkdir(mode=0o755)
    public = (keys_dir / "release.pub").read_text(encoding="utf-8").strip()
    signers.write_text(f'release@eve namespaces="git" {public}\n', encoding="utf-8")
    signers.chmod(0o644)
    origin, work, repo = tmp_path / "origin.git", tmp_path / "work", tmp_path / "opt"
    _git(tmp_path, "init", "-q", "--bare", "-b", "eve", str(origin))
    _git(tmp_path, "init", "-q", "-b", "eve", str(work))
    _git(work, "remote", "add", "origin", str(origin))
    _commit(
        work,
        "v1",
        {
            "CHANGELOG.md": _changelog("0.0.1"),
            SCRIPT_PATH: OLD_SCRIPT,
            CHECK: _unit("v1"),
            APPLY: _unit("v1"),
        },
    )
    _sign(work, key, "eve-v0.0.1")
    _git(work, "push", "-q", "origin", "eve", "--tags")
    _git(tmp_path, "clone", "-q", "-b", "eve", str(origin), str(repo))
    _git(repo, "checkout", "-q", "--detach", "eve-v0.0.1")
    # What the installer put on the host for eve-v0.0.1.
    lib, units = tmp_path / "lib", tmp_path / "units"
    lib.mkdir()
    units.mkdir()
    (lib / "eve_updater.py").write_text(OLD_SCRIPT, encoding="utf-8")
    for path in (CHECK, APPLY):
        text = _unit("v1").replace("/opt/brain-eve", str(repo)).replace("CHANGE_ME", "tester")
        (units / Path(path).name).write_text(text, encoding="utf-8")
    return {
        "work": work,
        "repo": repo,
        "key": key,
        "signers": signers,
        "lib": lib,
        "units": units,
        "reloads": [],
    }


def _release(h: dict[str, Any], version: str, script: str) -> None:
    files = {
        "CHANGELOG.md": _changelog(version),
        SCRIPT_PATH: script,
        CHECK: _unit(f"v{version}"),
        APPLY: _unit(f"v{version}"),
        INSTALL: _unit(f"install {version}"),
    }
    _commit(h["work"], version, files)
    _sign(h["work"], h["key"], f"eve-v{version}")
    _git(h["work"], "push", "-q", "origin", "eve", "--tags")
    _git(h["repo"], "fetch", "-q", "origin", "+refs/heads/eve:refs/remotes/origin/eve", "--tags")
    _git(h["repo"], "checkout", "-q", "--detach", f"eve-v{version}")


def _install(h: dict[str, Any]) -> int:
    code: int = eve_updater.install_self(
        h["repo"],
        h["signers"],
        lib=h["lib"],
        unit_dir=h["units"],
        reload=lambda: h["reloads"].append(1),
    )
    return code


def test_the_new_updater_and_its_units_are_installed_from_the_signed_tag(
    self_host: dict[str, Any],
) -> None:
    h = self_host
    real = SCRIPT.read_text(encoding="utf-8")
    _release(h, "0.0.2", real)
    assert _install(h) == 0
    assert (h["lib"] / "eve_updater.py").read_text(encoding="utf-8") == real
    assert (h["lib"] / "eve_updater.py.prev").read_text(encoding="utf-8") == OLD_SCRIPT
    check = (h["units"] / "eve-updater-check.service").read_text(encoding="utf-8")
    assert "User=tester" in check
    assert f"{h['repo']} v0.0.2" in check
    assert (h["units"] / "eve-updater-install.service").exists()
    assert h["reloads"] == [1]
    record = json.loads((h["lib"] / "installed.json").read_text(encoding="utf-8"))
    assert record["tag"] == "eve-v0.0.2"
    # Nothing new: nothing written, no reload.
    assert _install(h) == 0
    assert h["reloads"] == [1]
    # Back on the older release ("Quay lại bản trước"): the newer updater stays.
    _git(h["repo"], "checkout", "-q", "--detach", "eve-v0.0.1")
    assert _install(h) == 0
    assert (h["lib"] / "eve_updater.py").read_text(encoding="utf-8") == real


def test_a_unit_changed_by_hand_is_left_alone(self_host: dict[str, Any]) -> None:
    h = self_host
    apply = h["units"] / "eve-updater-apply.service"
    apply.write_text(apply.read_text(encoding="utf-8") + "ReadWritePaths=/srv/data\n")
    _release(h, "0.0.2", SCRIPT.read_text(encoding="utf-8"))
    assert _install(h) == 0
    assert "ReadWritePaths=/srv/data" in apply.read_text(encoding="utf-8")
    assert "v0.0.2" in (h["units"] / "eve-updater-check.service").read_text(encoding="utf-8")


def test_a_script_that_fails_its_self_test_replaces_nothing(self_host: dict[str, Any]) -> None:
    h = self_host
    _release(h, "0.0.2", "import sys\nsys.exit(3)\n")
    assert _install(h) == 1
    assert (h["lib"] / "eve_updater.py").read_text(encoding="utf-8") == OLD_SCRIPT
    assert "v1" in (h["units"] / "eve-updater-check.service").read_text(encoding="utf-8")
    assert not list(h["lib"].glob(".*.new"))


def test_an_unsigned_head_installs_nothing(self_host: dict[str, Any]) -> None:
    h = self_host
    _commit(h["work"], "loose", {SCRIPT_PATH: "print('x')\n", "CHANGELOG.md": _changelog("0.0.2")})
    _git(h["work"], "tag", "eve-v0.0.2")
    _git(h["work"], "push", "-q", "origin", "eve", "--tags")
    _git(h["repo"], "fetch", "-q", "origin", "+refs/heads/eve:refs/remotes/origin/eve", "--tags")
    _git(h["repo"], "checkout", "-q", "--detach", "eve-v0.0.2")
    assert _install(h) == 0
    assert (h["lib"] / "eve_updater.py").read_text(encoding="utf-8") == OLD_SCRIPT


def test_no_signing_keys_says_so_in_fixed_words_without_the_path(
    self_host: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    h = self_host
    secret_name = str(h["signers"])
    h["signers"].write_text("# nothing pinned\n", encoding="utf-8")
    with caplog.at_level("INFO", logger=eve_updater.logger.name):
        assert _install(h) == 0
    said = " ".join(r.getMessage() for r in caplog.records)
    assert "the list of signing keys is missing or empty" in said
    assert secret_name not in said
    assert "nothing pinned" not in said
    assert (h["lib"] / "eve_updater.py").read_text(encoding="utf-8") == OLD_SCRIPT


def test_selftest_of_this_copy() -> None:
    assert eve_updater.selftest() == 0
    assert eve_updater.main(["selftest"]) == 0
