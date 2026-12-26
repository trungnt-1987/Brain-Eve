# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Web tools and SSRF protection (EVE-029)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

import httpx
import pytest

from eve.mcp.types import ToolContext, ToolError
from eve.tools.web import (
    WebFetcher,
    WebSearch,
    _duck_target,
    _is_duckduckgo,
    html_to_text,
    ip_allowed,
    web_tools,
)

PUBLIC = "93.184.215.14"


@pytest.mark.parametrize(
    ("address", "ok"),
    [
        ("8.8.8.8", True),
        ("2606:4700:4700::1111", True),
        ("127.0.0.1", False),
        ("10.1.2.3", False),
        ("172.16.0.1", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),  # noqa: S104
        ("224.0.0.1", False),
        ("::1", False),
        ("fd00:ec2::254", False),
        ("fe80::1%eth0", False),
        ("::ffff:127.0.0.1", False),
        ("::ffff:8.8.8.8", True),
        ("64:ff9b::a00:1", False),
        ("2002:c0a8:0101::1", False),
        ("not-an-ip", False),
    ],
)
def test_ip_allowed(address: str, ok: bool) -> None:
    assert ip_allowed(address) is ok


def resolver(table: dict[str, list[str]]):  # type: ignore[no-untyped-def]
    async def resolve(host: str, port: int) -> list[str]:
        if host not in table:
            raise OSError("nx")
        return table[host]

    return resolve


def fetcher(handler, table: dict[str, list[str]] | None = None) -> WebFetcher:  # type: ignore[no-untyped-def]
    return WebFetcher(
        max_bytes=50_000,
        ports=[80, 443],
        resolver=resolver(table or {"example.com": [PUBLIC]}),
        transport=httpx.MockTransport(handler),
    )


PAGE = (
    "<html><head><title>Ví dụ</title><style>x{}</style></head><body><h1>Chào</h1>"
    "<script>alert(1)</script><p>Nội dung &amp; thêm</p></body></html>"
)


def test_fetch_reads_text_and_pins_ip() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text=PAGE, headers={"content-type": "text/html; charset=utf-8"})

    text = asyncio.run(fetcher(handler).read_page("https://example.com/a?b=1#frag", 10_000))
    assert "Title: Ví dụ" in text
    assert "Nội dung & thêm" in text
    assert "alert" not in text
    assert "untrusted" in text
    assert seen[0].url.host == PUBLIC
    assert seen[0].headers["host"] == "example.com"
    assert seen[0].extensions["sni_hostname"] == "example.com"


@pytest.mark.parametrize(
    ("html", "title", "text"),
    [
        # HTML lets a page leave out </head>, <body> and more: all of these gave no text.
        ("<head><title>Tin</title><body><p>Nội dung</p></body>", "Tin", "Nội dung"),
        ("<head><title>Tin</title><meta charset=utf-8><p>Nội dung", "Tin", "Nội dung"),
        ("<head><title>Tin</title>Nội dung", "Tin", "Nội dung"),
        # What belongs to the head still stays out.
        ("<head><style>x{}</style><script>a<b</script></head><p>Có", "", "Có"),
        ("<head><noscript><img src=x>ẩn</noscript><title>T</title></head>Có", "T", "Có"),
    ],
)
def test_a_page_without_a_closing_head_keeps_its_text(html: str, title: str, text: str) -> None:
    """DEV5-05."""
    assert html_to_text(html) == (title, text)


def test_a_page_that_drips_is_given_up() -> None:
    """DEV5-05: ``timeout`` is per piece, so one byte now and then held the call for ever."""

    async def drip() -> AsyncIterator[bytes]:
        while True:
            yield b"x"
            await asyncio.sleep(0.02)

    slow = fetcher(lambda _: httpx.Response(200, content=drip()))
    slow.total = 0.2

    async def run() -> None:
        async with asyncio.timeout(5):
            await slow.fetch("https://example.com/")

    with pytest.raises(ToolError, match="took too long"):
        asyncio.run(run())


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("ftp://example.com/", "only http"),
        ("http://user:pw@example.com/", "user name"),
        ("http://example.com:22/", "port 22"),
        ("http://internal.lan/", "blocked"),
        ("http://rebind.test/", "blocked"),
        ("http://nx.test/", "cannot resolve"),
        ("http:///nohost", "no host"),
    ],
)
def test_fetch_refuses(url: str, message: str) -> None:
    table = {"internal.lan": ["192.168.1.10"], "rebind.test": [PUBLIC, "127.0.0.1"]}
    f = fetcher(lambda r: httpx.Response(200), {**table, "example.com": [PUBLIC]})
    with pytest.raises(ToolError, match=message):
        asyncio.run(f.fetch(url))


def test_redirect_to_internal_is_blocked() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data"})

    with pytest.raises(ToolError, match="blocked"):
        asyncio.run(fetcher(handler).fetch("http://example.com/"))


def test_redirect_loop_and_errors() -> None:
    loop = fetcher(lambda r: httpx.Response(301, headers={"location": "/again"}))
    with pytest.raises(ToolError, match="too many redirects"):
        asyncio.run(loop.fetch("http://example.com/"))
    with pytest.raises(ToolError, match="HTTP 404"):
        asyncio.run(fetcher(lambda r: httpx.Response(404)).fetch("http://example.com/"))
    with pytest.raises(ToolError, match="without location"):
        asyncio.run(fetcher(lambda r: httpx.Response(302)).fetch("http://example.com/"))


def test_body_limit_and_types() -> None:
    big = fetcher(
        lambda r: httpx.Response(
            200, content=b"a" * 200_000, headers={"content-type": "text/plain"}
        )
    )
    _, _, body = asyncio.run(big.fetch("http://example.com/"))
    assert len(body) == 50_000
    image = fetcher(
        lambda r: httpx.Response(200, content=b"x", headers={"content-type": "image/png"})
    )
    with pytest.raises(ToolError, match="unsupported"):
        asyncio.run(image.read_page("http://example.com/", 100))
    weird = fetcher(
        lambda r: httpx.Response(
            200, content=b"hello", headers={"content-type": "text/plain; charset=nope"}
        )
    )
    assert asyncio.run(weird.read_page("http://example.com/", 3)).endswith("hel\n…")


def test_html_to_text() -> None:
    title, text = html_to_text(
        "<title> A  B </title><div>x</div><div>y</div><noscript>z</noscript>"
    )
    assert title == "A B"
    assert text == "x\n\ny"


def test_search_providers() -> None:
    def brave(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-subscription-token"] == "k"
        return httpx.Response(
            200,
            json={
                "web": {"results": [{"title": "T", "url": "https://t", "description": "<b>d</b>"}]}
            },
        )

    s = WebSearch("brave", key=lambda: "k", searxng_url=None, transport=httpx.MockTransport(brave))
    assert s.configured
    assert asyncio.run(s.search("q", 3)) == [{"title": "T", "url": "https://t", "snippet": "d"}]

    def searx(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/search"
        return httpx.Response(200, json={"results": [{"title": "S", "url": "u", "content": "c"}]})

    s2 = WebSearch(
        "searxng",
        key=lambda: None,
        searxng_url="http://10.0.0.5:8888/",
        transport=httpx.MockTransport(searx),
    )
    assert s2.configured
    assert asyncio.run(s2.search("q", 3))[0]["title"] == "S"
    # Brave picked but without a key: DuckDuckGo still answers (no key needed).
    assert WebSearch("brave", key=lambda: None, searxng_url=None).sources() == ["duckduckgo"]
    off = WebSearch("none", key=lambda: "k", searxng_url="http://s")
    assert not off.configured
    with pytest.raises(ToolError):
        asyncio.run(off.search("q", 1))


def test_a_source_that_fails_hands_over_to_the_next() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if request.url.host == "api.search.brave.com":
            return httpx.Response(429)
        if request.url.host == "10.0.0.5":
            raise httpx.ConnectError("down")
        return httpx.Response(200, text=DUCK_PAGE)

    s = WebSearch(
        "searxng",
        key=lambda: "k",
        searxng_url="http://10.0.0.5:8888",
        transport=httpx.MockTransport(handler),
    )
    assert s.sources() == ["searxng", "brave", "duckduckgo"]
    assert asyncio.run(s.search("q", 2))[0]["title"] == "Hà Nội & Wikipedia"
    assert seen == ["10.0.0.5", "api.search.brave.com", "html.duckduckgo.com"]

    def all_down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    dead = WebSearch(
        "duckduckgo", key=lambda: None, searxng_url=None, transport=httpx.MockTransport(all_down)
    )
    with pytest.raises(ToolError, match="duckduckgo: ConnectError"):
        asyncio.run(dead.search("q", 1))


DUCK_PAGE = """
<div class="result results_links result--ad">
  <a class="result__a" href="https://duckduckgo.com/y.js?ad_provider=x">Ad</a>
</div>
<div class="result results_links">
  <h2><a rel="nofollow" class="result__a"
     href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fvi.wikipedia.org%2Fwiki%2FH%C3%A0_N%E1%BB%99i&amp;rut=x"
     >Hà <b>Nội</b> &amp; Wikipedia</a></h2>
  <a class="result__snippet" href="//duckduckgo.com/l/?uddg=x">Thủ đô của <b>Việt Nam</b>.</a>
</div>
<div class="result"><a class="result__a" href="https://example.org/two">Two</a>
  <td class="result-snippet result__snippet">Second</td></div>
<div class="result"><a class="result__a" href="/relative">Rel</a></div>
"""


def test_duckduckgo_is_the_default_and_needs_no_key() -> None:
    from eve.core.config import Settings

    assert Settings.model_fields["web_search_provider"].default == "duckduckgo"

    def duck(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.host == "html.duckduckgo.com"
        assert b"q=th%E1%BB%9Di+ti%E1%BA%BFt" in request.content
        return httpx.Response(200, text=DUCK_PAGE)

    s = WebSearch(
        "duckduckgo", key=lambda: None, searxng_url=None, transport=httpx.MockTransport(duck)
    )
    assert s.configured
    assert asyncio.run(s.search("thời tiết", 5)) == [
        {
            "title": "Hà Nội & Wikipedia",
            "url": "https://vi.wikipedia.org/wiki/Hà_Nội",
            "snippet": "Thủ đô của Việt Nam.",
        },
        {"title": "Two", "url": "https://example.org/two", "snippet": "Second"},
    ]
    assert len(asyncio.run(s.search("thời tiết", 1))) == 1
    assert "web_search" in {t.name for t in web_tools(fetcher(duck), s)}


def test_tool_wrappers() -> None:
    page = fetcher(lambda r: httpx.Response(200, text="hi", headers={"content-type": "text/plain"}))
    s = WebSearch(
        "searxng",
        key=lambda: None,
        searxng_url="http://s",
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"results": []})),
    )
    tools = {t.name: t for t in web_tools(page, s)}
    ctx = ToolContext()
    assert "hi" in str(asyncio.run(tools["web_fetch"].handler({"url": "http://example.com"}, ctx)))
    assert str(
        asyncio.run(tools["web_search"].handler({"query": "x", "count": "bad"}, ctx))
    ).endswith("[]")
    with pytest.raises(ToolError):
        asyncio.run(tools["web_fetch"].handler({}, ctx))
    with pytest.raises(ToolError):
        asyncio.run(tools["web_search"].handler({"query": " "}, ctx))
    assert json.loads("[]") == []
    assert "web_search" not in {
        t.name for t in web_tools(page, WebSearch("none", key=lambda: None, searxng_url=None))
    }


def test_transport_errors_become_tool_errors() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    tools = {
        t.name: t
        for t in web_tools(fetcher(boom), WebSearch("none", key=lambda: None, searxng_url=None))
    }
    with pytest.raises(ToolError, match="ConnectError"):
        asyncio.run(tools["web_fetch"].handler({"url": "http://example.com"}, ToolContext()))


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("duckduckgo.com", True),
        ("html.duckduckgo.com", True),
        ("HTML.DuckDuckGo.com.", True),
        ("evilduckduckgo.com", False),
        ("duckduckgo.com.evil.example", False),
        ("notduckduckgo.com", False),
        ("", False),
        (None, False),
    ],
)
def test_only_duckduckgo_itself_counts_as_duckduckgo(host: str | None, expected: bool) -> None:
    assert _is_duckduckgo(host) is expected


def test_a_look_alike_host_is_not_unwrapped_as_a_duckduckgo_link() -> None:
    real = "//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fa"
    sub = "https://html.duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fa"
    fake = "https://evilduckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fa"
    assert _duck_target(real) == "https://example.org/a"
    assert _duck_target(sub) == "https://example.org/a"
    assert _duck_target(fake) == fake


def test_a_result_on_a_look_alike_host_is_kept_and_a_duckduckgo_one_is_dropped() -> None:
    page = (
        '<a class="result__a" href="https://evilduckduckgo.com/page">Look-alike</a>'
        '<a class="result__a" href="https://html.duckduckgo.com/y.js?x=1">Ad</a>'
        '<a class="result__a" href="https://example.org/real">Real</a>'
    )

    def duck(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=page)

    search = WebSearch(
        "duckduckgo", key=lambda: None, searxng_url=None, transport=httpx.MockTransport(duck)
    )
    urls = [r["url"] for r in asyncio.run(search.search("q", 10))]
    assert "https://example.org/real" in urls
    assert "https://evilduckduckgo.com/page" in urls
    assert "https://html.duckduckgo.com/y.js?x=1" not in urls
