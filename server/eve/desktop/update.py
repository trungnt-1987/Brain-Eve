# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Eve for Windows brings itself up to date from its GitHub releases (ADR 0029, point 9).

Twice a day Eve asks for the signed description of the newest version (:mod:`eve.desktop.signed`).
A newer one shows a line in the window: the user installs it now, tonight, or not at all. Then
Eve downloads the setup file, compares its size and SHA-256 with the signed ones and hands it to
the window, which runs it. The setup unpacks next to the running program and only then asks Eve
to end, so a setup that fails half way changes nothing.

``status.json`` has the shape the updater on a server writes, so the bell, the red dot and the
release notes come from the same code (:mod:`eve.system.updates`).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import shutil
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

import httpx

from eve import __version__
from eve.core import hostos
from eve.desktop import signed
from eve.desktop.fetch import FetchError, ask, digest, fetch
from eve.desktop.start import UPDATES_FOLDER
from eve.system.updates import STATUS_NAME, version_key

logger = logging.getLogger(__name__)

RELEASES = "https://github.com/trungnt-1987/Brain-Eve/releases"
SIGNED_FILE = "EveBrain-windows.update"
SETUP_FILE = "EveBrain-Setup.exe"
#: Where GitHub sends the download on to.
HOSTS = ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")

PLAN_FILE = "plan.json"
FIRST_CHECK_S = 60.0
CHECK_S = 12 * 3600.0
#: After a check without an answer, and between two looks whether the night has come.
AGAIN_S = 3600.0
#: How often "now" looks whether the meeting being recorded is over.
RECORDING_LOOK_S = 5.0
LOOK_S = 60.0
#: Pressing "Kiểm tra" more often than this shows the last answer.
CHECK_GAP_S = 20.0
#: "Tối nay": from 22:00 to 6:00 by the computer's clock.
NIGHT = (22, 6)
#: Room that must be left over on every disk: Eve does not start with less than MIN_FREE_MB
#: (start.py), and the old program is deleted only after the new one started.
SPARE = 1_600_000_000

When = Literal["now", "tonight"]
Phase = Literal["idle", "downloading", "installing", "failed"]
#: Why an update did not happen: disk, network, damaged (not what was signed), setup (it could
#: not put the new files in place), in_use (Eve or one of its files did not close), terms (the new
#: version has other terms and nobody agreed to them).
Problem = Literal["disk", "network", "damaged", "setup", "in_use", "terms"]
#: Exit codes of the setup (desktop/windows/bo-cai/bo-cai.nsi); any other one is "setup".
CODES: dict[int, Problem] = {1: "terms", 4: "terms", 5: "in_use", 6: "disk"}


class UpdateFailedError(Exception):
    def __init__(self, reason: Problem) -> None:
        super().__init__(reason)
        self.reason: Problem = reason


def _write(path: Path, data: bytes) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(data)
    hostos.replace(tmp, path)


class WindowsUpdates:
    """One per server, only in Eve for Windows."""

    def __init__(
        self,
        home: Path,
        app: Path,
        *,
        run_setup: Callable[[Path, bool], None],
        quiet: Callable[[], Awaitable[bool]],
        recording: Callable[[], Awaitable[bool]],
        transport: httpx.AsyncBaseTransport | None = None,
        now: Callable[[], datetime] = lambda: datetime.now().astimezone(),
        keys: tuple[str, ...] = signed.KEYS,
    ) -> None:
        self.folder = home / UPDATES_FOLDER
        self.app = app
        self._run_setup = run_setup
        self._quiet = quiet
        self._recording = recording
        self._transport = transport
        self._now = now
        self._keys = keys
        self._wake = asyncio.Event()
        self._ended = asyncio.Event()
        self._checking = asyncio.Lock()
        self._code = 0
        self.checked_at: datetime | None = None
        self.check_ok: bool | None = None
        self.phase: Phase = "idle"
        self.problem: Problem | None = None
        #: Everything is here; a meeting is still being recorded.
        self.waiting = False
        self.done = 0
        self.setup = self._kept()
        self.when: When | None = self._plan()

    # -- what is known -------------------------------------------------------------------------

    @staticmethod
    def _newer(setup: signed.Setup, than: str) -> bool:
        theirs, ours = version_key(setup.version), version_key(than)
        return theirs is not None and ours is not None and theirs > ours

    def _kept(self) -> signed.Setup | None:
        """The newer version found before the last end of Eve. The rest of an update that is
        done goes away here: the setup file alone is larger than most people's data."""
        with contextlib.suppress(OSError, signed.NotSignedError):
            setup = signed.read((self.folder / SIGNED_FILE).read_bytes(), self._keys)
            if self._newer(setup, than=__version__):
                return setup
        self._tidy()
        return None

    def _tidy(self) -> None:
        for name in (SIGNED_FILE, PLAN_FILE, STATUS_NAME, SETUP_FILE, f"{SETUP_FILE}.part"):
            with contextlib.suppress(OSError):
                (self.folder / name).unlink(missing_ok=True)

    def _plan(self) -> When | None:
        """ "Tối nay" stays chosen while Eve or the computer is off."""
        with contextlib.suppress(OSError, ValueError, AttributeError):
            plan = json.loads((self.folder / PLAN_FILE).read_text(encoding="utf-8"))
            if self.setup is not None and plan.get("version") == self.setup.version:
                return "tonight"
        return None

    def choose(self, when: When | None) -> None:
        """ "Cập nhật ngay", "Tối nay", or neither."""
        if self.phase in ("downloading", "installing"):
            return
        self.when = when if self.setup is not None else None
        self.phase, self.problem = "idle", None
        path = self.folder / PLAN_FILE
        if self.when == "tonight" and self.setup is not None:
            _write(path, json.dumps({"version": self.setup.version}).encode())
        else:
            path.unlink(missing_ok=True)
        self._wake.set()

    # -- asking GitHub -------------------------------------------------------------------------

    async def check(self) -> bool:
        """Ask for the newest version; whether there was a usable answer."""
        async with self._checking:
            now = datetime.now(UTC)
            if self.checked_at and now - self.checked_at < timedelta(seconds=CHECK_GAP_S):
                return bool(self.check_ok)
            if self.phase in ("downloading", "installing"):
                return True
            ok = False
            try:
                raw = await self._signed_file()
                if raw is not None:
                    await asyncio.to_thread(self._found, raw)
                ok = True
            except (httpx.HTTPError, httpx.InvalidURL) as exc:
                logger.info("update check: no answer (%s)", type(exc).__name__)
            except signed.NotSignedError as exc:
                logger.warning("update check: refused: %s", exc)
            except OSError as exc:
                logger.warning("update check: not saved (%s)", type(exc).__name__)
            self.checked_at, self.check_ok = now, ok
            return ok

    async def _signed_file(self) -> bytes | None:
        """``None``: the newest release has nothing for Windows, or not yet."""
        url = f"{RELEASES}/latest/download/{SIGNED_FILE}"
        async with ask(url, hosts=HOSTS, transport=self._transport) as answer:
            if answer.status_code == 404:
                return None
            answer.raise_for_status()
            raw = b""
            async for piece in answer.aiter_bytes():
                raw += piece
                if len(raw) > signed.MAX_BYTES:
                    raise signed.NotSignedError("too large")
            return raw

    def _found(self, raw: bytes) -> None:
        setup = signed.read(raw, self._keys)
        if not self._newer(setup, than=self.setup.version if self.setup else __version__):
            return  # never back to an older one, whatever the release page says
        self.folder.mkdir(exist_ok=True)
        for name in (SETUP_FILE, f"{SETUP_FILE}.part"):
            (self.folder / name).unlink(missing_ok=True)
        _write(self.folder / SIGNED_FILE, raw)
        self._tell(setup)
        self.setup = setup
        if self.when is not None:  # "tonight" and "now" meant the newest one
            self.choose(self.when)

    def _tell(self, setup: signed.Setup) -> None:
        """For the bell, the red dot and the release notes."""
        releases = [
            {
                "tag": f"eve-v{notes.version}",
                "version": notes.version,
                "commit": setup.commit if notes.version == setup.version else "0" * 40,
                "date": notes.released_on.isoformat() if notes.released_on else None,
                "sections": notes.sections,
                "signed": True,
            }
            for notes in setup.releases
        ]
        status = {
            "schema": 1,
            "updater": "windows",
            "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "check": {"ok": True},
            "releases": releases,
        }
        _write(self.folder / STATUS_NAME, json.dumps(status, ensure_ascii=False).encode("utf-8"))

    # -- the update ----------------------------------------------------------------------------

    def _room(self, setup: signed.Setup, have: int) -> None:
        """The download, and the new program next to the old one."""
        needs: dict[int, tuple[Path, int]] = {}
        wanted = ((self.folder, setup.size - have), (self.app.parent, setup.installed))
        for path, size in wanted:
            disk = path.stat().st_dev
            needs[disk] = (path, needs.get(disk, (path, 0))[1] + size)
        if any(shutil.disk_usage(path).free < size + SPARE for path, size in needs.values()):
            raise UpdateFailedError("disk")

    def _progress(self, done: int) -> None:
        self.done = done

    async def _download(self, setup: signed.Setup) -> Path:
        """The setup file, whole and exactly the signed one."""
        return await fetch(
            f"{RELEASES}/download/eve-v{setup.version}/{SETUP_FILE}",
            self.folder / SETUP_FILE,
            size=setup.size,
            sha256=setup.sha256,
            hosts=HOSTS,
            room=lambda have: self._room(setup, have),
            progress=self._progress,
            transport=self._transport,
        )

    async def _update(self, setup: signed.Setup) -> None:
        """``when`` says whether it is "tonight": nobody is there to answer the setup, and the
        moment must still be right once the file is there."""
        tonight = self.when == "tonight"
        self.phase, self.problem = "downloading", None
        try:
            path = await self._download(setup)
            if tonight and not await self._good_moment():
                self.phase = "idle"  # the file stays, for the next quiet hour
                return
            while await self._recording():
                self.waiting = True
                await asyncio.sleep(RECORDING_LOOK_S)
            if tonight and self.waiting and not await self._good_moment():
                self.phase, self.waiting = "idle", False
                return  # a meeting began just then: whoever held it may still be here
            self.waiting = False
            # The file that runs is the signed one, not only the one that arrived.
            if (await asyncio.to_thread(digest, path)).hexdigest() != setup.sha256:
                path.unlink(missing_ok=True)
                raise UpdateFailedError("damaged")
            # Tried once: a night that fails does not come back every night.
            self.phase = "idle"
            self.choose(None)
            self.phase = "installing"
            self._ended.clear()
            self._run_setup(path, tonight)
            # The window always says how it ended. When it worked, this program ends before.
            await self._ended.wait()
            self._fail(setup, CODES.get(self._code, "setup"))
        except (UpdateFailedError, FetchError) as exc:
            self._fail(setup, exc.reason)
        except (httpx.HTTPError, httpx.InvalidURL):
            self._fail(setup, "network")
        except OSError as exc:
            logger.warning("update: %s", type(exc).__name__)
            self._fail(setup, "disk")

    def _fail(self, setup: signed.Setup, problem: Problem) -> None:
        self.phase = "idle"
        self.choose(None)
        self.phase, self.problem = "failed", problem
        logger.warning("update to %s failed: %s", setup.version, problem)

    def ended(self, code: int) -> None:
        """The window says the setup ended without the new version: while Eve ran, or after it
        had closed Eve already and brought the old one back."""
        if self.phase == "installing":
            self._code = code
            self._ended.set()
        elif self.setup is not None and self.phase == "idle":
            self._fail(self.setup, CODES.get(code, "setup"))

    async def _good_moment(self) -> bool:
        """Night, and nobody at the computer."""
        hour = self._now().hour
        return (hour >= NIGHT[0] or hour < NIGHT[1]) and await self._quiet()

    async def run(self) -> None:
        """Until cancelled."""
        clock = asyncio.get_running_loop().time
        next_check = clock() + FIRST_CHECK_S
        while True:
            self._wake.clear()
            try:
                if self.setup is None:
                    self._tidy()  # the setup may still have run when Eve started
                if clock() >= next_check:
                    next_check = clock() + (CHECK_S if await self.check() else AGAIN_S)
                if self.setup is not None and (
                    self.when == "now" or (self.when == "tonight" and await self._good_moment())
                ):
                    await self._update(self.setup)
            except Exception:
                logger.exception("the update could not be looked after")
            wait = LOOK_S if self.when else max(1.0, next_check - clock())
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), wait)
