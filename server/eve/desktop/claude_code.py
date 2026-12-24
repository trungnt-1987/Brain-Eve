# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Claude Code comes from its maker, not with the setup of Eve for Windows (ADR 0027, point 8).

It is not open source, so the package has only the name, size and SHA-256 of the file Anthropic
publishes with ``claude-agent-sdk`` on PyPI (``claude-code.json``, written when the package is
built). Eve fetches that file in the background and takes ``claude.exe`` out of it.

It stays in ``claude-code`` next to the program, so an update of Eve does not fetch it again. That
folder is also the user's choice: the setup makes it when the box is ticked, the Models page makes
it later, and without it nothing is fetched. When a new Eve needs another version, the one that is
there works until the other one has arrived.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import hashlib
import logging
import os
import re
import shutil
import time
import zipfile
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from eve.core import hostos
from eve.desktop.fetch import PIECE, FetchError, digest, fetch

logger = logging.getLogger(__name__)

ABOUT_FILE = "claude-code.json"
FOLDER = "claude-code"
PROGRAM = "claude.exe"
INSIDE = "claude_agent_sdk/_bundled/claude.exe"
HOSTS = ("files.pythonhosted.org",)
#: Room that must be left over: Eve does not start with less than 1 GB (start.py).
SPARE = 1_100_000_000
#: Between two looks whether it is wanted and there, and after each failure in a row.
LOOK_S = 60.0
PAUSES = (60.0, 300.0, 1800.0, 3600.0)
#: Whole downloads that came to nothing (a wrong file, or something takes it away each time):
#: after this many only the user asks for another one.
WHOLE_MAX = 3
#: What Eve puts into the folder, and so what it may take out again.
_OURS = re.compile(r"moi|\d+(\.\d+){1,3}(\.whl(\.part)?)?")

#: absent: nobody asked for it. waiting: it comes in a moment.
Phase = Literal["absent", "waiting", "downloading", "unpacking", "ready", "failed"]
#: blocked: Windows or a virus scanner does not let Eve put the file there.
Problem = Literal["disk", "network", "damaged", "blocked"]


class About(BaseModel):
    """The one version this Eve was built and tested with."""

    version: str = Field(pattern=r"^\d+(\.\d+){1,3}$")
    url: str = Field(pattern=r"^https://files\.pythonhosted\.org/[\w./-]+\.whl$")
    size: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    program_size: int = Field(gt=0)
    program_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class NoRoomError(Exception):
    pass


def read_about(app: Path) -> About | None:
    """``None``: a package with Claude Code inside, or Eve run from its source."""
    try:
        return About.model_validate_json((app / ABOUT_FILE).read_bytes())
    except (OSError, ValidationError) as exc:
        if not isinstance(exc, FileNotFoundError):
            logger.warning("%s cannot be read: %s", ABOUT_FILE, type(exc).__name__)
        return None


class ClaudeCode:
    """One per server, only in Eve for Windows."""

    def __init__(
        self, about: About, folder: Path, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.about = about
        self.folder = folder
        self._transport = transport
        self._wake = asyncio.Event()
        self._busy: Literal["downloading", "unpacking"] | None = None
        self._failures = 0
        self._spent = 0
        self._checked = False
        self.problem: Problem | None = None
        self.done = 0
        self._from: int | None = None

    # -- what is there -------------------------------------------------------------------------

    def _newest(self) -> Path:
        return self.folder / self.about.version / PROGRAM

    def _taken_away(self) -> bool:
        """It had arrived, and only its folder is left: a virus scanner took it."""
        return self._newest().parent.is_dir() and not self._newest().exists()

    def _check(self) -> None:
        """Once per start: a broken file (a power cut, say) is thrown away and fetched again."""
        with contextlib.suppress(OSError):
            path = self._newest()
            if path.exists() and digest(path).hexdigest() != self.about.program_sha256:
                logger.warning("Claude Code on the disk is not the known file: fetched again")
                hostos.rmtree(path.parent)

    def _whole(self) -> bool:
        with contextlib.suppress(OSError):
            return self._newest().stat().st_size == self.about.program_size
        return False

    def program(self) -> str | None:
        """The ``claude`` to run now, or ``None`` while there is none."""
        if self._whole():
            return str(self._newest())
        with contextlib.suppress(OSError):
            for path in sorted(self.folder.glob(f"[0-9]*/{PROGRAM}"), reverse=True):
                if path.parent.name != self.about.version:
                    return str(path)
        return None

    @property
    def phase(self) -> Phase:
        if self.program() is not None:
            return "ready"
        if self._busy is not None:
            return self._busy
        if self.problem is not None:
            return "failed"
        return "waiting" if self.folder.is_dir() else "absent"

    def want(self) -> None:
        """The user asks for it, or for another try."""
        self.folder.mkdir(exist_ok=True)
        if self._busy is None and self._taken_away():
            hostos.rmtree(self._newest().parent, ignore_errors=True)
        self.problem = None
        self._failures = self._spent = 0
        self._wake.set()

    # -- fetching it ---------------------------------------------------------------------------

    def _room(self, have: int) -> None:
        need = self.about.size - have + self.about.program_size + SPARE
        if shutil.disk_usage(self.folder).free < need:
            raise NoRoomError

    def _unpack(self, wheel: Path) -> None:
        """Only the one program, checked again: it is what runs."""
        fresh = self.folder / "moi"
        hostos.rmtree(fresh, ignore_errors=True)
        fresh.mkdir()
        seen = hashlib.sha256()
        with (
            zipfile.ZipFile(wheel) as archive,
            archive.open(INSIDE) as source,
            (fresh / PROGRAM).open("wb") as target,
        ):
            while piece := source.read(PIECE):
                seen.update(piece)
                target.write(piece)
        if seen.hexdigest() != self.about.program_sha256:
            hostos.rmtree(fresh, ignore_errors=True)
            raise FetchError("damaged")
        hostos.rmtree(self.folder / self.about.version, ignore_errors=True)
        for pause in (0.2, 0.5, 1.0, 2.0, None):
            try:
                os.replace(fresh, self.folder / self.about.version)
                return
            except PermissionError:  # a virus scanner is still reading the new file
                if pause is None:
                    raise
                time.sleep(pause)

    def _tidy(self) -> None:
        """What this version does not need. An older program that still runs goes next time."""
        for path in self.folder.iterdir():
            if path.name == self.about.version or not _OURS.fullmatch(path.name):
                continue
            if path.is_dir():
                hostos.rmtree(path, ignore_errors=True)
            else:
                with contextlib.suppress(OSError):
                    path.unlink()

    def _progress(self, done: int) -> None:
        if self._from is None:
            self._from = done
        self.done = done

    async def _get(self) -> None:
        about = self.about
        self._busy, self.done, self._from = "downloading", 0, None
        try:
            wheel = await fetch(
                about.url,
                self.folder / f"{about.version}.whl",
                size=about.size,
                sha256=about.sha256,
                hosts=HOSTS,
                room=self._room,
                progress=self._progress,
                transport=self._transport,
            )
            self._spent += 1
            self._busy = "unpacking"
            await asyncio.to_thread(self._unpack, wheel)
            self.problem, self._failures, self._checked = None, 0, True
            logger.info("Claude Code %s is there", about.version)
        except NoRoomError:
            self._fail("disk")
        except FetchError as exc:
            if exc.reason == "damaged" and self._busy == "downloading":
                self._spent += 1
            self._fail(exc.reason)
        except (httpx.HTTPError, httpx.InvalidURL):
            self._fail("network")
        except (OSError, zipfile.BadZipFile, KeyError) as exc:
            full = isinstance(exc, OSError) and exc.errno == errno.ENOSPC
            self._fail("disk" if full else "blocked", exc)
        finally:
            self._busy = None

    def _fail(self, problem: Problem, exc: Exception | None = None) -> None:
        self.problem = problem
        if problem == "network" and self._from is not None and self.done > self._from:
            self._failures = 0  # it came further: soon again
        self._failures += 1
        why = f" ({type(exc).__name__})" if exc else ""
        logger.warning("Claude Code did not arrive: %s%s", problem, why)

    async def run(self) -> None:
        """Until cancelled."""
        while True:
            self._wake.clear()
            wait = LOOK_S
            try:
                if self.folder.is_dir():
                    if not self._checked:
                        await asyncio.to_thread(self._check)
                        self._checked = True
                    if self._taken_away() or (self._spent >= WHOLE_MAX and not self._whole()):
                        # Fetched again it would go the same way: the user allows it first.
                        if self.problem is None:
                            self._fail("blocked")
                    elif not self._whole():
                        await self._get()
                    if self._whole():
                        self.problem = None
                        await asyncio.to_thread(self._tidy)
                    elif self._taken_away() or self._spent >= WHOLE_MAX:
                        pass  # only look: it may come back out of quarantine
                    elif self._failures:
                        wait = PAUSES[min(self._failures, len(PAUSES)) - 1]
            except Exception:
                logger.exception("Claude Code could not be looked after")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), wait)
