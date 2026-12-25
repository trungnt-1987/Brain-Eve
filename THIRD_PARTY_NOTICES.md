# Third-Party Notices

Eve One (formerly Brain Eve) is licensed under the MIT License (see `LICENSE`
and `NOTICE`). It was briefly relicensed to Apache-2.0 on 2026-11-19 in the
development branch only; the owner returned it to MIT on 2026-11-20 before
the first release (ADR 0011). No Apache-2.0 version of Eve One was released.

All source code of Eve One is original work, written from scratch for this
project (ADR 0003). The table below lists the third-party works that Eve One
includes (entries 2 to 6), and the one work it studied for reference only (entry 1),
which is kept as an acknowledgement. Each work keeps its own copyright notice
and license. The full license texts are in the `licenses/` folder. Per-file
details of any reused code are recorded in `REUSED-CODE.md`.

| # | Work | License | Full text | Used in Eve One | Status |
|---|------|---------|-----------|-------------------|--------|
| 1 | Reference project whose behaviour was studied (v0.593.0, commit `fe6c74c5`) | MIT | `licenses/javis-os-MIT.txt` | **Nothing.** Reference only: no source code, text, strings or assets are copied, adapted or reused | Acknowledgement only. Eve One is a complete rewrite (ADR 0003, decision N11). Kept by owner decision D1 on 2026-11-20 (`docs/isms/danh-gia/2026-11-19-ra-soat-license-v0.0.0.md`) |
| 2 | harness2 (Google LLC) | Apache-2.0 | `licenses/harness2-Apache-2.0.txt` | `third_party/harness2/` (vendored verbatim, commit `1cfe254e`) | Present since EVE-041 (2026-11-19), unmodified |
| 3 | Be Vietnam Pro font (The Be Vietnam Pro Project Authors), via `@fontsource/be-vietnam-pro` 5.3.0 | OFL-1.1 | `licenses/be-vietnam-pro-OFL-1.1.txt` | Font files bundled into the built web assets (weights 400–700); the license is also shipped at `/licenses/be-vietnam-pro-OFL-1.1.txt` | Added in M9 PR1 (2026-11-25), unmodified |
| 4 | highlight.js 11.11.1 (Ivan Sagalaev and contributors) | BSD-3-Clause | `licenses/highlight.js-BSD-3-Clause.txt` | Code colouring in Eve's chat answers: the core and 17 language files are bundled into the built web assets through `rehype-highlight`; the license is also shipped at `/licenses/highlight.js-BSD-3-Clause.txt` | Added in M9 PR4 (2026-11-26), unmodified |
| 5 | Simple Icons 16.39.0 and 15.22.0 (Simple Icons Collaborators), path data of 15 logos: Claude, Anthropic, DeepSeek, Google Gemini, OpenRouter, Telegram, WhatsApp, Messenger, GitHub, Google, Notion, Cloudflare, Meta, Threads (16.39.0) and OpenAI (15.22.0, the last release with it) | CC0-1.0 | `licenses/simple-icons-CC0-1.0.txt` | `web/src/features/models/logos.ts` and `web/src/features/mcp/ConnLogo.tsx`: the SVG path of each logo, shown small beside the provider's name on the Models page, the channel's name on "Kênh nhắn tin" and the connection's name on "Kết nối MCP" (v0.1.19); the license is also shipped at `/licenses/simple-icons-CC0-1.0.txt` | Added in M12 D2-10 (2026-12-03), channels and OpenAI added in D2-16/D2-19; unmodified |
| 6 | security-audit skill (Cloudflare, Inc., github.com/cloudflare/security-audit-skill), as shipped in the reference project's `.claude/skills/security-audit/` | MIT | `licenses/cloudflare-security-audit-skill-MIT.txt` (also `LICENSE.txt` beside the skill) | `server/eve/skills/system/security-audit/`: 20 of its 21 files copied verbatim (14 reference notes, the report schema, 2 validators and their tests, `LICENSE.txt`); `SKILL.md` keeps Cloudflare's text below its title as the reference project ships it (there, long dashes were replaced by short ones; nothing else changed) and adds an Eve front matter, "Khi nào dùng" and "Chạy trong Eve" above it | Added in v0.0.3 Đợt 2 PR 2F (2026-12-06), owner decision G3; only `SKILL.md` has Eve's added header |
| 7 | Eve Store packs: 21 works by other authors (agency-agents, ECC, Hermes Agent, Anthropic skills and plugins, Superpowers and others), listed one by one in `server/eve/store/bundled/NOTICES.md` | MIT (16 works), Apache-2.0 (4), BSD-3-Clause (1) | In each pack, `LICENSE.txt` (the original author's text); a skill that had its own licence file keeps it | `server/eve/store/bundled/packs/`: the text of assistants and skills copied word for word, installed into a Brain only when the owner presses "Cài đặt" in Eve Store; the Vietnamese names and short descriptions come from the sample store the packs were taken from | Added in v0.1.24 (2026-12-21), owner decision of 21/12; two packs left out for lack of the original licence text (Vercel) or of usable content (FlowKit) |

## Notes

- Apache-2.0 (#2): files must be kept verbatim; any unavoidable change must
  carry a notice that the file was modified. The pinned upstream tree has no
  `NOTICE` file.
- Apache-2.0 code inside an MIT project: harness2 keeps its own license and
  copyright; Eve One's `NOTICE` names it. Eve One's MIT license does not
  change the license of harness2.
- MIT (#1): no code or other material from this work is present in Eve One,
  so the MIT conditions are not triggered. Its license text is kept only as an
  acknowledgement. If any part were ever reused, it must first be approved by
  the owner, recorded in `REUSED-CODE.md`, and carry the MIT notice.
- Removed on 2026-11-18: CMU Pronouncing Dictionary (BSD-style), because the
  voice feature is out of scope for Eve One. The security-audit skill (MIT),
  removed the same day, came back as entry 6 in v0.0.3 (owner decision G3,
  2026-12-05): Cloudflare's own work, not the reference project's.
- MIT (#6): the copyright notice and license text travel with the skill
  (`LICENSE.txt` in its folder) and in `licenses/`. The skill's scripts
  (`validate-*.cjs`) run only inside the eve-sandbox container.
- Sandbox image (v0.0.3 2F): `sandbox/Dockerfile` copies the `node` binary
  (Node.js, MIT, with bundled dependencies under their own permissive
  licenses) and `libatomic.so.1` (GCC runtime library exception) from the
  official `node:26-bookworm-slim` image at build time. Nothing of Node.js is
  in this repository; images are built by each user (decision D2).
- Server image (v0.0.3 Đợt 5, 5C): the `codex` program of OpenAI's Codex CLI
  0.174.0 (Apache-2.0, "Copyright 2025 OpenAI") runs the ChatGPT card. It is
  not in this repository: `deploy/docker/fetch-codex.py` downloads the
  `@openai/codex` npm package for the machine's architecture at image build
  time, checks the package and the program against pinned SHA-256 values and
  keeps only the program, unmodified. Its license and NOTICE, taken verbatim
  from the upstream tag `rust-v0.174.0`, are in `licenses/` and travel in the
  image at `/usr/local/share/doc/codex/`. The program has Rust libraries
  compiled in under their own permissive licenses (the NOTICE names Ratatui,
  MIT). Eve runs it as a separate program and copies none of its code.
- Server image (v0.0.3 Đợt 5, 5E): **Piper** (`piper-tts` 1.9.0,
  GPL-3.0-or-later, by the Open Home Foundation and Michael Hansen; it embeds
  espeak-ng, GPL-3.0) reads answers aloud. It is installed at image build time
  into its own environment `/opt/piper` from PyPI wheels pinned by SHA-256
  (`deploy/docker/piper-requirements.txt`), with its dependencies onnxruntime
  (MIT), numpy (BSD-3-Clause and others), protobuf (BSD-3-Clause), flatbuffers
  (Apache-2.0), packaging (Apache-2.0 OR BSD-2-Clause) and pathvalidate (MIT).
  Eve runs `piper` as a separate program over stdin and a temporary file; Eve's
  code does not import or link it, and nothing of it is in this repository.
  The GPL-3.0 text is in `licenses/piper-GPL-3.0.txt` and in the image at
  `/usr/local/share/doc/piper/COPYING`; the corresponding source is the
  `piper-tts` 1.9.0 source package on PyPI and https://github.com/OHF-Voice/piper1-gpl.
  The voice `vi_VN-vais1000-medium` (rhasspy/piper-voices, MIT) is trained on
  the VAIS-1000 corpus (CC BY 4.0); attribution in
  `licenses/piper-voice-vais1000.txt` and `/usr/local/share/doc/piper/VOICE`.
- Server image (v0.1.30): **FFmpeg** (LGPL-2.1-or-later, with GPL-2.0-or-later
  parts as Debian builds it) reads the recordings of meetings. It is the
  unmodified Debian package `ffmpeg`, installed with `apt-get` at image build
  time together with the libraries it depends on; Eve runs it as a separate
  program over pipes and does not import or link it, and nothing of it is in
  this repository. Its copyright file is in the image at
  `/usr/share/doc/ffmpeg/copyright`; the corresponding source is the Debian
  source package `ffmpeg` (https://packages.debian.org/source/bookworm/ffmpeg,
  snapshots at https://snapshot.debian.org/package/ffmpeg/).
- Minutes of a meeting (v0.1.30): `python-docx` (MIT) writes the Word file; it
  brings `lxml` (BSD-3-Clause; its wheels bundle libxml2 and libxslt, MIT).
  `reportlab` (BSD-3-Clause) writes the PDF; it brings `charset-normalizer`
  (MIT). Runtime dependencies installed from PyPI, used unmodified, and only to
  write files, never to read one. No code is copied.
- Server image (v0.1.30): **Liberation Serif** (OFL-1.1, by Red Hat and Google)
  is the font of the PDF minutes, which carry the letters they use. It is the
  unmodified Debian package `fonts-liberation`, installed with `apt-get` at
  image build time; nothing of it is in this repository. Its copyright file is
  in the image at `/usr/share/doc/fonts-liberation/copyright`.
- Not copied into the repository, installed from npm at image build time:
  the Zalo personal sidecar depends on `zca-js` 2.3.0 (MIT, not yet official Zalo
  client) and its dependencies (MIT, ISC, BSD-3-Clause, MIT AND Zlib,
  WTFPL OR MIT). CI checks their licenses; the sidecar image keeps each
  package's own license file under `node_modules/`.
- Docker images (not part of this repository) also contain operating-system
  packages under their own licenses, e.g. `git` (GPL-2.0, run as a separate
  program) in the server image. Images are not published for v0.0.0; users
  build them locally from this repository (owner decision D2, 2026-11-20). If
  images are published later, the matching source offer must be published with
  them (see the M8 license review).
- Package of Eve for Windows (ADR 0029): `desktop/windows/thanh-phan.py` downloads the
  programs below when the package is built, checks each against a pinned SHA-256 and
  puts it beside Eve, unmodified. None of them is in this repository and Eve runs each
  as a separate program. **Git for Windows** (MinGit 2.56.1.2, GPL-2.0-only, with parts
  under their own licenses kept in `git/ucrt64/share/licenses/` and `git/usr/share/licenses/`;
  source: https://github.com/git-for-windows/git/tree/v2.56.1.windows.2 and
  https://github.com/git-for-windows/build-extra), **Node.js** 24.24.0 (MIT and the licenses in
  `licenses/node-LICENSE.txt`) for the Zalo personal helper, **rclone** 1.76.1 (MIT) for
  cloud backups, **cloudflared** 2026.12.2 (Apache-2.0) for Remote access, **FFmpeg** 9.1
  (LGPL-3.0-or-later, as it is built with `--enable-version3`; the build `n9.1-7-gb19b76de55-win64-lgpl` of
  https://github.com/BtbN/FFmpeg-Builds, tag `autobuild-2026-11-30-12-45`, whose scripts name the
  source of every library in it; FFmpeg itself:
  https://github.com/FFmpeg/FFmpeg/commit/b19b76de55) as a separate program that reads
  recordings and customers' videos, and Codex, Piper
  and the voice exactly as in the server image. Their license texts are in `licenses/`,
  which is part of the package. **Claude Code** (Anthropic PBC, all rights reserved,
  used under Anthropic's Commercial Terms) is **not** part of this package or of the setup:
  Eve downloads the unmodified `claude-agent-sdk` wheel that Anthropic publishes on PyPI to the
  user's computer at its first start, checks its SHA-256 and takes `claude.exe` out of it. **Python** 3.12 (PSF-2.0) is the
  python-build-standalone build that `uv` installs.
- The window of Eve for Windows and its small setup (`EveBrain-Setup-Web.exe`) are built with **Tauri** and other Rust crates (MIT,
  Apache-2.0, BSD, ISC, Zlib, MPL-2.0, Unicode-3.0). The build collects the license text of
  every crate compiled in into `licenses/rust-crates.txt` of the package, which the small setup
  installs too. The window shows its pages with the Microsoft Edge WebView2 Runtime that is part of Windows.
  Where it is missing, the setup or Eve downloads Microsoft's own installer of it from Microsoft and runs it when it carries
  Microsoft's valid signature; it is not part of this package.
- The setup and the uninstaller of Eve for Windows are made with **NSIS** 3.12 (zlib/libpng
  license; its LZMA module: CPL-1.0 with an exception that puts no condition on the setup files
  made with it). Copyright (C) 1999-2026 Contributors. Used unmodified, downloaded with a pinned
  SHA-256 when the setup is built.
- `certifi` (MPL-2.0) is a runtime dependency used unmodified.
- Project documents (EVE-095, M10): `pypdf` (BSD-3-Clause) reads PDF text and
  `defusedxml` (PSF-2.0) parses the XML inside .docx/.xlsx files. Both are
  runtime dependencies installed from PyPI, used unmodified, and run only in
  the separate, resource-limited extraction process. No code is copied.
- First setup (v0.0.3, 2026-12-05): `segno` (BSD-3-Clause) draws the QR code
  that adds Eve to an authenticator app, as an SVG image made on the server.
  Runtime dependency installed from PyPI, used unmodified. No code is copied.
- Pictures in chat (v0.0.3 Đợt 5, 5D): `pillow` (MIT-CMU / HPND) removes the
  metadata of attached photos and shrinks them. Its binary wheels bundle
  libjpeg-turbo (IJG, BSD-3-Clause, zlib), libpng (libpng-2.0), libwebp
  (BSD-3-Clause), zlib (Zlib), FreeType (FTL), Little CMS (MIT), libtiff
  (libtiff), OpenJPEG (BSD-2-Clause) and others, whose notices ship inside the
  wheel (`pillow-*.dist-info/licenses/LICENSE`). Runtime dependency installed from
  PyPI, used unmodified, and run only in a separate, resource-limited process.
  No code is copied.
- OFL-1.1 (#3): the font is used unmodified and is not sold on its own; the
  license text travels with the built web assets. The reserved font name is
  not used for any modified version.
- CC0-1.0 (#5): public-domain dedication, no conditions; credited anyway. The
  logos themselves are trademarks of their owners (Anthropic, DeepSeek, Google,
  OpenRouter, OpenAI, Telegram, Meta for WhatsApp and Messenger, VNG for Zalo, GitHub, Notion,
  Cloudflare, Microsoft).
  They only name the provider or channel next to its name and do not suggest
  endorsement. OpenAI's mark (used on the OpenAI and ChatGPT tiles) was removed
  from Simple Icons in 16.0.0; the path comes from 15.22.0, still CC0-1.0. Groq
  has no entry, so Eve shows a lettermark for it. The Zalo logo (v0.1.19) is not
  from Simple Icons: it is the current official logo of Zalo (VNG), supplied by
  the project owner and traced into a vector path in
  `web/src/features/channels/ChannelLogo.tsx`; it is a trademark of VNG, shown
  only next to the Zalo channel names and not as an endorsement.
- ChatGPT sign-in (M12 D2-11): Eve One uses the public OAuth client id of
  OpenAI's Codex CLI and OpenAI's device-code endpoints, the way the reference
  project (#1) does. Only these identifiers and the published protocol are used;
  no code is copied. The Models page states that this way in is not yet official.
- BSD-3-Clause (#4): binary redistribution must reproduce the copyright
  notice, the conditions and the disclaimer, so the full text ships with the
  built web assets. The highlight.js name is not used to endorse Eve One.
- Web dependencies installed from npm and bundled into the web assets (MIT
  or ISC, e.g. React, react-router, i18next, lucide-react, and for chat
  Markdown react-markdown, remark-gfm, rehype-highlight and their unified
  dependencies) are listed with their licenses in `web/package-lock.json`.
  The Second Brain graph (M9 PR5, owner approval 2026-11-27) uses `d3-force`
  3.0.1 and its dependencies `d3-dispatch`, `d3-quadtree` and `d3-timer`
  (ISC, Mike Bostock) unmodified, only to compute node positions; drawing and
  interaction are Eve's own code.
- Accessibility tests (M9 PR10b): `axe-core` 4.14.0 and `@axe-core/playwright`
  4.14.0 (MPL-2.0, Deque Systems) are dev dependencies of the end-to-end tests
  in `tests/e2e/` only. They are installed from npm, used unmodified, never
  bundled into the web assets or any image, and no code is copied. MPL-2.0
  applies per file, so Eve One's own test files stay MIT.
