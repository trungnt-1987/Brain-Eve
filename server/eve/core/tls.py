# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The TLS settings every outgoing HTTP client shares.

``httpx`` reads the whole list of trusted certificates again for each client, about 5 ms (twice
that behind a proxy) during which no chat and no request moves. Eve makes a client per call, so
they all take the one kept here: ``verify=shared_tls()``.
"""

from __future__ import annotations

import os
import ssl
import threading

_lock = threading.Lock()
_contexts: dict[tuple[str | None, ...], ssl.SSLContext] = {}


def shared_tls(*, trust_env: bool = True) -> ssl.SSLContext:
    """What ``httpx`` itself would build, built once: certifi's list or, unless the client has
    ``trust_env=False``, the one that ``SSL_CERT_FILE`` or ``SSL_CERT_DIR`` names. Another file
    in those variables makes another context; a changed file is read at the next start of Eve.
    Never change the context that comes back."""
    names = ("SSL_CERT_FILE", "SSL_CERT_DIR") if trust_env else ()
    import httpx  # only when something goes out: the ``eve`` command starts faster

    key = tuple(os.environ.get(name) for name in names)
    with _lock:
        found = _contexts.get(key)
        if found is None:
            found = _contexts[key] = httpx.create_ssl_context(trust_env=trust_env)
        return found


def never_sent(error: Exception) -> bool:
    """Whether a request failed before anything of it left Eve (no name found, no connection):
    only then may it be sent again without the risk of doing the same thing twice."""
    import httpx

    return isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout))
