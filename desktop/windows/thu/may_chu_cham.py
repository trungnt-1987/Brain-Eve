# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A slow server that hangs up once, for the trial of the small setup: may_chu_cham.py FILE PORT."""

import re
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PIECES = 12
cut = False


class Slow(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        global cut
        data = Path(sys.argv[1]).read_bytes()
        found = re.match(r"bytes=(\d+)-", self.headers.get("Range", ""))
        start = int(found[1]) if found else 0
        print("asked from", start, flush=True)
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(data) - start))
        self.end_headers()
        size = len(data) // PIECES + 1
        for at in range(start, len(data), size):
            if at > len(data) // 2 and not cut:
                cut = True
                return
            self.wfile.write(data[at : at + size])
            time.sleep(0.5)


HTTPServer(("127.0.0.1", int(sys.argv[2])), Slow).serve_forever()
