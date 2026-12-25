# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Puts the programs Eve works with into the package of Eve for Windows (ADR 0029).

Only pinned versions from their makers, only when the SHA-256 written here matches: anything else
stops the build. Codex and the voice go through the same scripts as the Docker image, so both have
the same versions. Raise a version: download the file, compare it with the sum its maker
publishes, then change the line below and THIRD_PARTY_NOTICES.md.

Usage: python thanh-phan.py <package folder>
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DOCKER = REPO / "deploy" / "docker"
GIT, NODE, RCLONE = "2.56.1.2", "24.24.0", "1.76.1"
#: The same as in the tunnel image: sidecars/tunnel/Dockerfile.
CLOUDFLARED = "2026.12.2"
FFMPEG_BUILD, FFMPEG = "autobuild-2026-11-30-12-45", "ffmpeg-n9.1-7-gb19b76de55-win64-lgpl-9.1"
GITHUB = "https://github.com"
FILES = {
    "git": (
        f"{GITHUB}/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-{GIT}-64-bit.zip",
        "e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28",
    ),
    "node": (
        f"https://nodejs.org/dist/v{NODE}/win-x64/node.exe",
        "48d1892809ac34d21aed7b21b3fbf6d6a4273b34a6637215e02f2d8fcefcb38e",
    ),
    "rclone": (
        f"{GITHUB}/rclone/rclone/releases/download/v{RCLONE}/rclone-v{RCLONE}-windows-amd64.zip",
        "dd427474e0cdb8bf1461c742340c893f153ec7bede92e5c1c80659248ec1dfa8",
    ),
    # LGPL build without the GPL parts. The last build of a month is kept for two years.
    "ffmpeg": (
        f"{GITHUB}/BtbN/FFmpeg-Builds/releases/download/{FFMPEG_BUILD}/{FFMPEG}.zip",
        "b6542fbb6d391bab3c52f77210e2403b3804b90241c3099f8497d8f4ca772536",
    ),
    "cloudflared": (
        f"{GITHUB}/cloudflare/cloudflared/releases/download/{CLOUDFLARED}/"
        "cloudflared-windows-amd64.exe",
        "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264",
    ),
}

LICENSE_FILE = re.compile(r"(LICEN[CS]E|COPYING|NOTICE|COPYRIGHT)", re.IGNORECASE)


def fetch(name: str) -> bytes:
    url, expected = FILES[name]
    with urllib.request.urlopen(url, timeout=300) as response:  # noqa: S310  # nosec B310  # nosemgrep  # fixed https URL
        data: bytes = response.read()
    got = hashlib.sha256(data).hexdigest()
    if got != expected:
        raise SystemExit(f"{name}: checksum mismatch ({got})")
    print(f"{name}: {len(data) / 1e6:.0f} MB checked")
    return data


def put(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def git(app: Path) -> None:
    folder = (app / "git").resolve()
    with zipfile.ZipFile(io.BytesIO(fetch("git"))) as archive:
        for entry in archive.infolist():
            if not (folder / entry.filename).resolve().is_relative_to(folder):
                raise SystemExit("git: a file outside its folder")
        archive.extractall(folder)


def node(app: Path) -> None:
    put(app / "node" / "node.exe", fetch("node"))


def rclone(app: Path) -> None:
    with zipfile.ZipFile(io.BytesIO(fetch("rclone"))) as archive:
        inside = f"rclone-v{RCLONE}-windows-amd64/rclone.exe"
        put(app / "rclone" / "rclone.exe", archive.read(inside))


def ffmpeg(app: Path) -> None:
    with zipfile.ZipFile(io.BytesIO(fetch("ffmpeg"))) as archive:
        put(app / "ffmpeg" / "ffmpeg.exe", archive.read(f"{FFMPEG}/bin/ffmpeg.exe"))
        put(app / "licenses" / "ffmpeg-LICENSE.txt", archive.read(f"{FFMPEG}/LICENSE.txt"))


def tunnel(app: Path) -> None:
    used = re.search(
        r"^ARG CLOUDFLARED_TAG=(\S+)$",
        (REPO / "sidecars/tunnel/Dockerfile").read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    if used is None or used[1] != CLOUDFLARED:
        raise SystemExit("cloudflared: not the version of the tunnel image")
    put(app / "tunnel" / "cloudflared.exe", fetch("cloudflared"))
    shutil.copy(REPO / "sidecars/tunnel/supervisor.py", app / "tunnel")


def codex(app: Path) -> None:
    (app / "codex").mkdir(parents=True, exist_ok=True)
    program = app / "codex" / "codex.exe"
    subprocess.run([sys.executable, DOCKER / "fetch-codex.py", "windows", program], check=True)  # noqa: S603


def piper(app: Path) -> None:
    folder = app / "piper"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(Path(__file__).with_name("piper.py"), folder)
    voices = [sys.executable, DOCKER / "fetch-piper-voice.py", folder / "voices"]
    subprocess.run(voices, check=True)  # noqa: S603
    pip = ["-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-compile"]
    exact = ["--only-binary=:all:", "--require-hashes", "--platform=win_amd64", "--no-deps"]
    what = ["--python-version=3.12", "--target", folder / "lib", "-r"]
    where = DOCKER / "piper-requirements.txt"
    subprocess.run([sys.executable, *pip, *exact, *what, where], check=True)  # noqa: S603
    shutil.rmtree(folder / "lib" / "bin", ignore_errors=True)


def zalo(app: Path) -> None:
    """Zalo cá nhân as in its image: the source and its one library, without install scripts."""
    folder, source = app / "zalo-personal", REPO / "sidecars" / "zalo-personal"
    shutil.copytree(source / "src", folder / "src", dirs_exist_ok=True)
    for name in ("package.json", "package-lock.json"):
        shutil.copy(source / name, folder)
    npm = shutil.which("npm")
    if npm is None:
        raise SystemExit("npm is needed to build the package")
    install = ["ci", "--omit=dev", "--ignore-scripts", "--no-audit", "--no-fund", "--silent"]
    subprocess.run([npm, *install], cwd=folder, check=True)  # noqa: S603


def claude(app: Path) -> None:
    """Claude Code is not open source, so it does not travel with the setup: only what Eve needs to
    fetch the very same file by itself (eve.desktop.claude_code). The wheel it comes in is the one
    of python-requirements.txt."""
    packages = app / "python" / "Lib" / "site-packages"
    (info,) = packages.glob("claude_agent_sdk-*.dist-info")
    version = info.name.removesuffix(".dist-info").split("-")[1]
    with urllib.request.urlopen(  # nosec B310  # nosemgrep  # fixed https host
        f"https://pypi.org/pypi/claude-agent-sdk/{version}/json", timeout=60
    ) as response:
        files = json.load(response)["urls"]
    (wheel,) = [f for f in files if f["filename"].endswith("-win_amd64.whl")]
    pinned = Path(__file__).with_name("python-requirements.txt").read_text(encoding="utf-8")
    if f"--hash=sha256:{wheel['digests']['sha256']}" not in pinned:
        raise SystemExit("Claude Code: not the wheel of python-requirements.txt")
    inside = packages / "claude_agent_sdk" / "_bundled"
    program = inside / "claude.exe"
    with program.open("rb") as file:
        program_sha256 = hashlib.file_digest(file, "sha256").hexdigest()
    about = {
        "version": version,
        "url": wheel["url"],
        "size": wheel["size"],
        "sha256": wheel["digests"]["sha256"],
        "program_size": program.stat().st_size,
        "program_sha256": program_sha256,
    }
    put(app / "claude-code.json", json.dumps(about, indent=1).encode())
    shutil.rmtree(inside)
    if list(app.rglob("claude.exe")):
        raise SystemExit("Claude Code is still in the package")


def crates(app: Path) -> None:
    """The license texts of the Rust crates in EveBrain.exe and in the small setup."""
    cargo = shutil.which("cargo")
    if cargo is None:
        raise SystemExit("cargo is needed to build the package")
    found = {}
    for program in ("vo", "tai-ve"):
        manifest = Path(__file__).with_name(program) / "Cargo.toml"
        ask = ["metadata", "--format-version=1", "--locked", "--manifest-path", manifest]
        only = ["--filter-platform", "x86_64-pc-windows-msvc"]
        told = subprocess.run([cargo, *ask, *only], capture_output=True, check=True)  # noqa: S603
        for crate in json.loads(told.stdout)["packages"]:
            if crate["source"] is not None:  # or else Eve's own
                found[crate["name"], crate["version"]] = crate
    parts = []
    for _, crate in sorted(found.items()):
        folder = Path(crate["manifest_path"]).parent
        texts = [p for p in sorted(folder.iterdir()) if LICENSE_FILE.match(p.name) and p.is_file()]
        parts.append(f"==== {crate['name']} {crate['version']}: {crate['license']}\n")
        parts += [p.read_text(encoding="utf-8", errors="replace").strip() + "\n" for p in texts]
    put(app / "licenses" / "rust-crates.txt", "\n".join(parts).encode())


def main() -> int:
    app = Path(sys.argv[1]).resolve()
    parts = (git, node, rclone, ffmpeg, tunnel, codex, piper, zalo, claude, crates)
    with ThreadPoolExecutor(4) as pool:
        for task in [pool.submit(part, app) for part in parts]:
            task.result()
    shutil.copytree(REPO / "licenses", app / "licenses", dirs_exist_ok=True)
    for folder in sorted(p for p in app.iterdir() if p.is_dir()):
        size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) / 1e6
        print(f"{folder.name}: {size:.0f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
