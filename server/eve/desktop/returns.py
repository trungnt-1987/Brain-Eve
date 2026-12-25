# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Where a browser goes after a sign-in at another service (Google, Meta, a messaging platform).

On a server that browser is the one Eve is open in: it goes back to Eve's page. With Eve for
Windows the sign-in runs in the user's own browser, which has no Eve session: it only says that
all is done, and the Eve window opens the page with the result.
"""

from __future__ import annotations

from fastapi.responses import HTMLResponse, RedirectResponse, Response

from eve.state import CoreState

DONE_PAGE = """<!doctype html><html lang="vi"><meta charset="utf-8"><title>Eve Brain</title>
<body style="font-family:'Segoe UI',sans-serif;display:grid;place-items:center;height:90vh">
<main style="text-align:center"><h1 style="font-size:20px">Đã nhận kết quả đăng nhập</h1>
<p>Quay lại cửa sổ Eve để xem tiếp. Có thể đóng trang này.</p>
<p lang="en" style="opacity:.7">Go back to the Eve window to continue. This page can be closed.</p>
</main></body></html>"""


def back_to_eve(core: CoreState, path: str, *, asked: bool) -> Response:
    """``path`` is made by the callback itself, never taken from the request. ``asked``: a Brain
    waits for this answer; without that any web page could bring the Eve window to the front."""
    if core.desktop is not None:
        if asked:
            core.desktop.emit("open", url=path)
        response: Response = HTMLResponse(DONE_PAGE)
    else:
        # 303 drops the code from the address bar and the history.
        response = RedirectResponse(path, status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response
