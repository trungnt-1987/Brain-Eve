# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Page tools of the chat: read, publish, schedule, edit, delete and answer (v0.1.3).

Reading is ``readonly``; what visitors may have written (the feed, comments) counts as outside
text. Everything a stranger can see is ``full``
and ``public``: asked for by the chat's permission level, and always by the owner once the chat
holds outside text. Files come only from the Brain folder and only as pictures or videos; a web
address is handed to Meta, Eve never opens it.
"""

from __future__ import annotations

import asyncio
import json
import mimetypes
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from eve.core.errors import EveError
from eve.files.area import FileArea
from eve.mcp.types import Level, Receipt, Tool, ToolContext, ToolError, ToolResult
from eve.meta.graph import GRAPH_VIDEO, Graph, MetaError, object_id
from eve.meta.pages import MetaPage, MetaPages
from eve.projects.scope import ProjectView, ScopeOf, no_project

SOURCE = "facebook"
RUPLOAD = "https://rupload.facebook.com/video-upload"

PHOTO_EXTS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"})
THUMB_EXTS = frozenset({".jpg", ".jpeg", ".png"})
VIDEO_EXTS = frozenset({".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm", ".mpeg", ".mpg"})
PHOTO_MAX = 10 * 1024 * 1024
VIDEO_MAX = 1024 * 1024 * 1024
CHUNK = 1024 * 1024
PHOTO_TIMEOUT = 180.0
VIDEO_TIMEOUT = 900.0
TEXT_MAX = 60_000

#: Meta refuses a scheduled post closer than ten minutes; the call itself takes a moment.
MIN_LEAD = 11 * 60
PERIODS = ("day", "week", "days_28", "lifetime")
PAGE_METRICS = (
    "page_media_view",
    "page_total_media_view_unique",
    "page_post_engagements",
    "page_follows",
)
POST_METRICS = (
    "post_media_view",
    "post_total_media_view_unique",
    "post_clicks",
    "post_reactions_by_type_total",
)
INSTAGRAM_METRICS = ("saved", "shares", "reach", "views")
MAX_METRICS = 10
MAX_DAYS = 90
_METRIC = re.compile(r"[a-z][a-z0-9_]{1,63}")

CARD = "Kết nối MCP > Thư viện MCP > Kết nối Meta"
SIGN_IN_AGAIN = f"Tell the owner to sign in with Facebook again in {CARD}."
NEEDS_INSIGHTS = (
    "The sign-in lacks the permission to read these numbers. Tell the owner to add it to the Meta "
    f"app and sign in with Facebook again in {CARD}."
)

_PAGE = {
    "page": {
        "type": "string",
        "description": "Id or name of the Page. Leave out when only one Page is connected.",
    }
}
_WHEN = {
    "schedule_at": {
        "type": "string",
        "description": "Publish later: local time of the owner such as 2026-12-25T09:00, at "
        "least 10 minutes from now. Leave out to publish at once.",
    }
}
Handler = Callable[[dict[str, Any]], Awaitable[ToolResult]]
#: A tool that publishes files of the Brain also gets which projects its caller may see (H5).
FileHandler = Callable[[dict[str, Any], ProjectView], Awaitable[ToolResult]]


def _text(args: dict[str, Any], name: str, *, needed: bool = False) -> str:
    value = args.get(name)
    text = value.strip() if isinstance(value, str) else ""
    if needed and not text:
        raise ToolError(f"{name} is required")
    if len(text) > TEXT_MAX:
        raise ToolError(f"{name} is too long")
    return text


def _limit(args: dict[str, Any], default: int, most: int) -> str:
    value = args.get("limit")
    number = value if isinstance(value, int) and not isinstance(value, bool) else default
    return str(max(1, min(most, number)))


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _rows(answer: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in answer.get("data") or [] if isinstance(r, dict)]


def _count(value: Any) -> int:
    """The number in ``{"summary": {"total_count": n}}`` or ``{"count": n}``."""
    if not isinstance(value, dict):
        return 0
    summary = value.get("summary")
    found = summary.get("total_count") if isinstance(summary, dict) else value.get("count")
    return found if isinstance(found, int) else 0


@dataclass(frozen=True)
class Media:
    """A picture or a video: a web address for Meta to fetch, or a file of the Brain."""

    url: str = ""
    path: Path | None = None
    size: int = 0

    def part(self, stack: ExitStack[bool | None]) -> tuple[str, Any, str]:
        """The file as a part of a form; ``stack`` closes it."""
        if self.path is None:  # pragma: no cover - callers send the address instead
            raise ToolError("this is an address, not a file")
        kind = mimetypes.guess_type(self.path.name)[0] or "application/octet-stream"
        # A plain name: the real one may tell more than the owner wants to publish.
        return f"media{self.path.suffix.lower()}", stack.enter_context(self.path.open("rb")), kind

    async def chunks(self) -> AsyncIterator[bytes]:
        if self.path is None:  # pragma: no cover - callers send the address instead
            return
        handle = await asyncio.to_thread(self.path.open, "rb")
        try:
            while chunk := await asyncio.to_thread(handle.read, CHUNK):
                yield chunk
        finally:
            await asyncio.to_thread(handle.close)


class PageTools:
    """A tool provider of the Hub: the tools exist only while a Page is connected."""

    def __init__(
        self,
        pages: MetaPages,
        files: FileArea,
        zone: Callable[[], ZoneInfo],
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        scope: ScopeOf = no_project,
    ) -> None:
        self._scope = scope
        self._pages = pages
        self._files = files
        self._zone = zone
        self._now = now
        self._built: list[Tool] | None = None

    @property
    def _graph(self) -> Graph:
        return self._pages.graph

    def tools(self) -> list[Tool]:
        try:
            if not self._pages.pages():
                return []
        except EveError:
            return []
        if self._built is None:
            self._built = self._build()
        return self._built

    # -- helpers -------------------------------------------------------------------------------

    def _page(self, args: dict[str, Any], object_ref: str = "") -> MetaPage:
        """The Page a call is about: named, found in ``<page>_<post>``, or the only one."""
        pages = self._pages.pages()
        wanted = _text(args, "page")
        if wanted:
            low = wanted.casefold()
            found = [p for p in pages if p.id == wanted or p.name.casefold() == low]
            found = found or [p for p in pages if low in p.name.casefold()]
            if len(found) == 1:
                return found[0]
        elif "_" in object_ref:
            owner = next((p for p in pages if p.id == object_ref.split("_", 1)[0]), None)
            if owner is not None:
                return owner
        elif len(pages) == 1:
            return pages[0]
        if not wanted and len(pages) == 1:
            return pages[0]
        names = "; ".join(f"{p.name} ({p.id})" for p in pages)
        raise ToolError(f"say which Page in 'page': {names}")

    async def _call(self, page: MetaPage, method: str, path: str, **extra: Any) -> dict[str, Any]:
        try:
            return await self._graph.call(
                method, path, token=page.token, app_secret=page.app_secret, **extra
            )
        except MetaError as exc:
            if exc.token_gone or exc.permission:
                raise ToolError(f"{exc.message}. {SIGN_IN_AGAIN}") from None
            raise ToolError(exc.message) from None

    def _media(
        self, ref: Any, exts: frozenset[str], most: int, view: ProjectView, *, urls: bool = True
    ) -> Media:
        text = ref.strip() if isinstance(ref, str) else ""
        if not text:
            raise ToolError("give a file of the Brain or an https address")
        if "://" in text:
            parts = urlsplit(text)
            if not urls or parts.scheme != "https" or not parts.hostname or parts.username:
                raise ToolError("only a plain https address or a file of the Brain works here")
            return Media(url=text)
        if view.hides(text):  # before the disk is asked: nothing there may answer otherwise
            raise ToolError(f"no such file in the Brain: {text}")
        rel, path = self._files.resolve(text)
        if path.suffix.lower() not in exts:
            raise ToolError("this file type is not accepted: " + ", ".join(sorted(exts)))
        if view.hides(rel) or not path.is_file():
            raise ToolError(f"no such file in the Brain: {rel}")
        size = path.stat().st_size
        if not 0 < size <= most:
            raise ToolError(f"the file must be at most {most // (1024 * 1024)} MB and not empty")
        return Media(path=path, size=size)

    def _when(self, args: dict[str, Any]) -> int | None:
        text = _text(args, "schedule_at")
        if not text:
            return None
        if text.isascii() and text.isdigit() and len(text) <= 11:
            stamp = int(text)
        else:
            try:
                moment = datetime.fromisoformat(text)
            except ValueError:
                raise ToolError("schedule_at must look like 2026-12-25T09:00") from None
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=self._zone())
            stamp = int(moment.timestamp())
        if stamp < self._now().timestamp() + MIN_LEAD:
            raise ToolError("schedule_at must be more than 10 minutes from now")
        return stamp

    def _local(self, stamp: Any) -> str:
        try:
            moment = datetime.fromtimestamp(int(float(stamp)), UTC)
        except (TypeError, ValueError, OverflowError, OSError):
            return ""
        return moment.astimezone(self._zone()).strftime("%Y-%m-%d %H:%M")

    def _published(self, page: MetaPage, post_id: Any, stamp: int | None, what: str) -> Receipt:
        answer = {"ok": True, "page": page.name, "post_id": str(post_id or "")}
        if stamp is None:
            return Receipt(_dump(answer), label=f"Đã đăng {what} lên Trang {page.name}")
        when = self._local(stamp)
        answer["scheduled_for"] = when
        return Receipt(_dump(answer), label=f"Đã hẹn đăng {what} lên Trang {page.name}: {when}")

    # -- reading -------------------------------------------------------------------------------

    async def _list(self, _: dict[str, Any]) -> ToolResult:
        pages = self._pages.pages()
        return _dump([{"id": p.id, "name": p.name, "instagram": p.instagram_name} for p in pages])

    async def _posts(self, args: dict[str, Any]) -> ToolResult:
        page = self._page(args)
        answer = await self._call(
            page,
            "GET",
            f"{page.id}/feed",
            params={
                "fields": "id,message,story,created_time,permalink_url,shares,"
                "comments.summary(true).limit(0),reactions.summary(true).limit(0)",
                "limit": _limit(args, 10, 100),
            },
        )
        posts = [
            {
                "id": r.get("id"),
                "text": r.get("message") or r.get("story") or "",
                "time": r.get("created_time"),
                "link": r.get("permalink_url"),
                "shares": _count(r.get("shares")),
                "comments": _count(r.get("comments")),
                "reactions": _count(r.get("reactions")),
            }
            for r in _rows(answer)
        ]
        return _dump({"page": page.name, "posts": posts})

    async def _comments(self, args: dict[str, Any]) -> ToolResult:
        post = object_id(_text(args, "post_id", needed=True), "post_id")
        page = self._page(args, post)
        answer = await self._call(
            page,
            "GET",
            f"{post}/comments",
            params={
                "fields": "id,from,message,created_time,like_count",
                "order": "reverse_chronological",
                "limit": _limit(args, 25, 100),
            },
        )
        comments = []
        for r in _rows(answer):
            who = r.get("from")
            comments.append(
                {
                    "id": r.get("id"),
                    "from": who.get("name") if isinstance(who, dict) else "",
                    "text": r.get("message") or "",
                    "time": r.get("created_time"),
                    "likes": r.get("like_count"),
                }
            )
        return _dump({"page": page.name, "post_id": post, "comments": comments})

    async def _scheduled(self, args: dict[str, Any]) -> ToolResult:
        page = self._page(args)
        answer = await self._call(
            page,
            "GET",
            f"{page.id}/scheduled_posts",
            params={
                "fields": "id,message,scheduled_publish_time",
                "limit": _limit(args, 25, 100),
            },
        )
        rows = sorted(_rows(answer), key=lambda r: self._local(r.get("scheduled_publish_time")))
        posts = [
            {
                "id": r.get("id"),
                "text": r.get("message") or "",
                "scheduled_for": self._local(r.get("scheduled_publish_time")),
            }
            for r in rows
        ]
        return _dump({"page": page.name, "posts": posts})

    async def _numbers(
        self, page: MetaPage, target: str, metrics: list[str], params: dict[str, str]
    ) -> tuple[list[dict[str, Any]], list[str], MetaError | None]:
        """``(metrics, names Meta refused, the refusal when nothing came back)``. Meta refuses a
        whole question for one retired metric, so a refused one is asked again by name."""

        async def ask(names: list[str]) -> list[dict[str, Any]]:
            answer = await self._graph.call(
                "GET",
                f"{target}/insights",
                token=page.token,
                app_secret=page.app_secret,
                params={**params, "metric": ",".join(names)},
            )
            return [
                {
                    "metric": r.get("name"),
                    "values": [
                        {k: v[k] for k in ("end_time", "value") if k in v}
                        for v in r.get("values") or []
                        if isinstance(v, dict)
                    ],
                }
                for r in _rows(answer)
            ]

        try:
            return await ask(metrics), [], None
        except MetaError as exc:
            if len(metrics) == 1 or exc.permission or exc.token_gone or not exc.meta_code:
                return [], metrics, exc
            last = exc
        rows: list[dict[str, Any]] = []
        refused: list[str] = []
        for name in metrics:
            try:
                rows.extend(await ask([name]))
            except MetaError as exc:
                refused.append(name)
                last = exc
        return rows, refused, None if rows else last

    def _range(self, args: dict[str, Any]) -> dict[str, str]:
        today = self._now().astimezone(self._zone()).date()
        since_text, until_text = _text(args, "since"), _text(args, "until")
        try:
            until = date.fromisoformat(until_text) if until_text else today
            since = date.fromisoformat(since_text) if since_text else until - timedelta(days=28)
        except (ValueError, OverflowError):
            raise ToolError("since and until must look like 2026-12-25") from None
        if not 0 <= (until - since).days <= MAX_DAYS:
            raise ToolError(f"since must be before until, at most {MAX_DAYS} days apart")
        return {"since": since.isoformat(), "until": until.isoformat()}

    async def _insights(self, args: dict[str, Any]) -> ToolResult:
        post = _text(args, "post_id")
        post = object_id(post, "post_id") if post else ""
        page = self._page(args, post)
        raw = args.get("metrics")
        asked = [m for m in raw if isinstance(m, str)] if isinstance(raw, list) else []
        if any(not _METRIC.fullmatch(m) for m in asked):
            raise ToolError("metrics must be names such as page_post_engagements")
        metrics = list(dict.fromkeys(asked))[:MAX_METRICS]
        if post:
            params = {"period": "lifetime"}
        else:
            period = _text(args, "period") or "day"
            if period not in PERIODS:
                raise ToolError("period must be one of: " + ", ".join(PERIODS))
            params = {"period": period, **self._range(args)}
        rows, refused, error = await self._numbers(
            page, post or page.id, metrics or list(POST_METRICS if post else PAGE_METRICS), params
        )
        if error is not None:
            hint = f". {NEEDS_INSIGHTS}" if error.permission else ""
            raise ToolError(error.message + hint)
        answer = {"page": page.name, "object": post or page.id, **params, "metrics": rows}
        if refused:
            answer["refused"] = refused
        return _dump(answer)

    async def _instagram_posts(self, args: dict[str, Any]) -> ToolResult:
        page = self._page(args)
        if not page.instagram_id:
            raise ToolError(
                "no Instagram professional account came with this Page. Tell the owner to link it "
                f"in the Page's settings, then sign in with Facebook again in {CARD}."
            )
        answer = await self._call(
            page,
            "GET",
            f"{page.instagram_id}/media",
            params={
                "fields": "id,caption,media_type,media_product_type,timestamp,permalink,"
                "like_count,comments_count",
                "limit": _limit(args, 10, 25),
            },
        )
        posts, note = [], ""
        for r in _rows(answer):
            post = {
                "id": r.get("id"),
                "type": r.get("media_product_type") or r.get("media_type"),
                "text": str(r.get("caption") or "")[:200],
                "time": r.get("timestamp"),
                "link": r.get("permalink"),
                "likes": r.get("like_count"),
                "comments": r.get("comments_count"),
            }
            if not note:
                target = object_id(r.get("id"), "media id")
                rows, _, error = await self._numbers(page, target, list(INSTAGRAM_METRICS), {})
                if error is not None and error.permission:
                    note = NEEDS_INSIGHTS  # the same for every post: not asked again
                for row in rows:
                    if row["values"]:
                        post[str(row["metric"])] = row["values"][-1].get("value")
            posts.append(post)
        result = {"page": page.name, "instagram": page.instagram_name, "posts": posts}
        return _dump(result | ({"note": note} if note else {}))

    # -- writing -------------------------------------------------------------------------------

    async def _feed(
        self, page: MetaPage, text: str, stamp: int | None, what: str, extra: dict[str, str]
    ) -> ToolResult:
        data = dict(extra)
        if text:
            data["message"] = text
        if stamp is not None:
            data |= {
                "published": "false",
                "scheduled_publish_time": str(stamp),
                "unpublished_content_type": "SCHEDULED",
            }
        answer = await self._call(page, "POST", f"{page.id}/feed", data=data)
        return self._published(page, answer.get("id"), stamp, what)

    async def _post(self, args: dict[str, Any]) -> ToolResult:
        text, link = _text(args, "message"), _text(args, "link")
        if not text and not link:
            raise ToolError("message or link is required")
        if link and urlsplit(link).scheme not in ("http", "https"):
            raise ToolError("link must be a web address")
        stamp = self._when(args)
        return await self._feed(
            self._page(args), text, stamp, "bài viết", {"link": link} if link else {}
        )

    async def _upload(self, page: MetaPage, photo: Media, data: dict[str, str]) -> dict[str, Any]:
        path = f"{page.id}/photos"
        if photo.url:
            return await self._call(page, "POST", path, data={**data, "url": photo.url})
        with ExitStack() as stack:
            return await self._call(
                page,
                "POST",
                path,
                data=data,
                files={"source": photo.part(stack)},
                timeout=PHOTO_TIMEOUT,
            )

    async def _with_photos(
        self, page: MetaPage, photos: list[Media], text: str, stamp: int | None, what: str
    ) -> ToolResult:
        """One post holding photos uploaded first, unseen by anybody."""
        hidden = {"published": "false"} | ({"temporary": "true"} if stamp is not None else {})
        attached: dict[str, str] = {}
        for index, photo in enumerate(photos):
            answer = await self._upload(page, photo, hidden)
            attached[f"attached_media[{index}]"] = _dump(
                {"media_fbid": object_id(answer.get("id"), "photo id")}
            )
        return await self._feed(page, text, stamp, what, attached)

    async def _photo(self, args: dict[str, Any], view: ProjectView) -> ToolResult:
        photo = await asyncio.to_thread(self._media, args.get("photo"), PHOTO_EXTS, PHOTO_MAX, view)
        stamp, page, text = self._when(args), self._page(args), _text(args, "message")
        if stamp is not None:
            return await self._with_photos(page, [photo], text, stamp, "ảnh")
        answer = await self._upload(page, photo, {"caption": text} if text else {})
        return self._published(page, answer.get("post_id") or answer.get("id"), None, "ảnh")

    async def _album(self, args: dict[str, Any], view: ProjectView) -> ToolResult:
        refs = args.get("photos")
        if not isinstance(refs, list) or not 2 <= len(refs) <= 10:
            raise ToolError("an album needs 2 to 10 photos")
        # Every file is checked before the first one is sent.
        photos = [
            await asyncio.to_thread(self._media, ref, PHOTO_EXTS, PHOTO_MAX, view) for ref in refs
        ]
        stamp, page = self._when(args), self._page(args)
        return await self._with_photos(page, photos, _text(args, "message"), stamp, "album ảnh")

    async def _video(self, args: dict[str, Any], view: ProjectView) -> ToolResult:
        video = await asyncio.to_thread(self._media, args.get("video"), VIDEO_EXTS, VIDEO_MAX, view)
        cover = (
            await asyncio.to_thread(
                lambda: self._media(args["thumbnail"], THUMB_EXTS, PHOTO_MAX, view, urls=False)
            )
            if _text(args, "thumbnail")
            else None
        )
        page = self._page(args)
        data = {"description": _text(args, "message"), "title": _text(args, "title")}
        data = {k: v for k, v in data.items() if v}
        if args.get("reel") is True:
            return await self._reel(page, video, cover, data)
        if video.url:
            data["file_url"] = video.url
        with ExitStack() as stack:
            files = {} if video.url else {"source": video.part(stack)}
            if cover is not None:
                files["thumb"] = cover.part(stack)
            answer = await self._call(
                page,
                "POST",
                f"{page.id}/videos",
                data=data,
                files=files or None,
                host=GRAPH_VIDEO,
                timeout=VIDEO_TIMEOUT,
            )
        return self._video_sent(page, answer.get("id"), "video")

    def _video_sent(self, page: MetaPage, video_id: Any, what: str, note: str = "") -> Receipt:
        text = "Facebook processes the video for some minutes before it shows."
        answer = {"ok": True, "page": page.name, "video_id": str(video_id or "")}
        return Receipt(
            _dump(answer | {"note": f"{text} {note}".strip()}),
            label=f"Đã đăng {what} lên Trang {page.name}",
        )

    async def _reel(
        self, page: MetaPage, video: Media, cover: Media | None, data: dict[str, str]
    ) -> ToolResult:
        path = f"{page.id}/video_reels"
        opened = await self._call(page, "POST", path, data={"upload_phase": "start"})
        video_id = object_id(opened.get("video_id"), "video id")
        headers = {"Authorization": f"OAuth {page.token}"}
        if video.url:
            headers["file_url"] = video.url
        else:
            size = str(video.size)
            headers |= {"offset": "0", "file_size": size, "Content-Length": size}
        sent = await self._call(
            page,
            "POST",
            f"{self._graph.version}/{video_id}",
            headers=headers,
            content=None if video.url else video.chunks(),
            host=RUPLOAD,
            versioned=False,
            timeout=VIDEO_TIMEOUT,
        )
        if sent.get("success") is not True:
            raise ToolError("Facebook did not take the video; nothing was published")
        finish = {"upload_phase": "finish", "video_id": video_id, "video_state": "PUBLISHED"}
        await self._call(page, "POST", path, data={**finish, **data})
        note = ""
        if cover is not None:
            try:
                with ExitStack() as stack:
                    await self._call(
                        page,
                        "POST",
                        f"{video_id}/thumbnails",
                        data={"is_preferred": "true"},
                        files={"source": cover.part(stack)},
                        timeout=PHOTO_TIMEOUT,
                    )
            except ToolError as exc:  # the Reel is out: only its cover is missing
                note = f"The cover picture was not set: {exc.message}"
        return self._video_sent(page, video_id, "Reels", note)

    async def _edit(self, args: dict[str, Any]) -> ToolResult:
        post = object_id(_text(args, "post_id", needed=True), "post_id")
        text = _text(args, "message", needed=True)
        page = self._page(args, post)
        await self._call(page, "POST", post, data={"message": text})
        return Receipt(
            _dump({"ok": True, "page": page.name, "post_id": post}),
            label=f"Đã sửa bài trên Trang {page.name}",
        )

    async def _delete(self, args: dict[str, Any]) -> ToolResult:
        post = object_id(_text(args, "post_id", needed=True), "post_id")
        page = self._page(args, post)
        # Read first: a wrong id stops here, and the words stay in the chat for a new post.
        old = await self._call(page, "GET", post, params={"fields": "id,message,created_time"})
        await self._call(page, "DELETE", post)
        answer = {
            "ok": True,
            "page": page.name,
            "post_id": post,
            "deleted_text": str(old.get("message") or "")[:2000],
            "created_time": old.get("created_time"),
            "note": "Deleted for good: Facebook keeps no copy.",
        }
        return Receipt(_dump(answer), label=f"Đã xoá bài trên Trang {page.name}", untrusted=True)

    async def _reply(self, args: dict[str, Any]) -> ToolResult:
        comment, post = _text(args, "comment_id"), _text(args, "post_id")
        target = object_id(comment or post, "comment_id or post_id")
        text = _text(args, "message", needed=True)
        # A comment id starts with the post, not with the Page.
        page = self._page(args, "" if comment else target)
        answer = await self._call(page, "POST", f"{target}/comments", data={"message": text})
        return Receipt(
            _dump({"ok": True, "page": page.name, "comment_id": answer.get("id")}),
            label=f"Đã bình luận trên Trang {page.name}",
        )

    # -- the list ------------------------------------------------------------------------------

    def _tool(
        self,
        name: str,
        description: str,
        properties: dict[str, Any],
        run: Handler | None = None,
        *,
        with_files: FileHandler | None = None,
        required: tuple[str, ...] = (),
        write: bool = False,
        outside: bool = False,
        timeout: float | None = None,
    ) -> Tool:
        async def handler(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
            try:
                if with_files is not None:
                    return await with_files(args, await asyncio.to_thread(self._scope, ctx))
                if run is None:  # pragma: no cover - every tool below names one of the two
                    raise ToolError("this tool does nothing")
                return await run(args)
            except ToolError:
                raise
            except EveError as exc:  # Meta refused, or the file in the Brain cannot be used
                raise ToolError(exc.message) from None

        return Tool(
            name=f"fb__{name}",
            description=f"[Facebook Page] {description}",
            parameters={
                "type": "object",
                "properties": properties,
                "required": list(required),
                "additionalProperties": False,
            },
            level=Level.FULL if write else Level.READONLY,
            source=SOURCE,
            handler=handler,
            untrusted_output=outside,
            public=write,
            lazy=True,
            timeout=timeout,
        )

    def _build(self) -> list[Tool]:
        text = {"type": "string"}

        def words(what: str) -> dict[str, Any]:
            return {"message": text | {"description": what}}

        def some(most: int) -> dict[str, Any]:
            return {"limit": {"type": "integer", "minimum": 1, "maximum": most}}

        post_id = {"post_id": text | {"description": "Id of the post, from fb__posts"}}
        photo = "Path of a picture in the Brain, or an https address"
        public = "A REAL, public action on the owner's Page. "
        return [
            self._tool("pages_list", "The connected Pages: id, name, Instagram.", {}, self._list),
            self._tool(
                "posts",
                "Recent posts of a Page with their shares, comments and reactions.",
                _PAGE | some(100),
                self._posts,
                outside=True,
            ),
            self._tool(
                "comments",
                "Comments under one post, newest first.",
                post_id | _PAGE | some(100),
                self._comments,
                required=("post_id",),
                outside=True,
            ),
            self._tool(
                "scheduled",
                "Posts waiting to be published, soonest first. Use it before changing the plan.",
                _PAGE | some(100),
                self._scheduled,
            ),
            self._tool(
                "insights",
                "Numbers of a Page between two dates (default: the last 28 days, at most 90), or "
                "of one post over its life with post_id: views, viewers, engagement, follows, "
                "clicks, reactions.",
                _PAGE
                | post_id
                | {
                    "metrics": {
                        "type": "array",
                        "items": text,
                        "maxItems": MAX_METRICS,
                        "description": "Other Graph API metric names. Empty: the usual ones.",
                    },
                    "period": {"type": "string", "enum": list(PERIODS)},
                    "since": text | {"description": "First day, 2026-12-01"},
                    "until": text | {"description": "Last day, 2026-12-25"},
                },
                self._insights,
            ),
            self._tool(
                "instagram_posts",
                "Recent posts of the Instagram account linked to a Page, with likes, comments, "
                "saves, shares, reach and views.",
                _PAGE | some(25),
                self._instagram_posts,
                timeout=PHOTO_TIMEOUT,
            ),
            self._tool(
                "post",
                public + "Publish a post (words, a link or both), now or at a time.",
                words("The words of the post") | {"link": text} | _WHEN | _PAGE,
                self._post,
                write=True,
            ),
            self._tool(
                "photo",
                public + "Publish one picture, now or at a time.",
                {"photo": text | {"description": photo}} | words("Caption") | _WHEN | _PAGE,
                with_files=self._photo,
                required=("photo",),
                write=True,
                timeout=PHOTO_TIMEOUT + 60,
            ),
            self._tool(
                "album",
                public + "Publish 2 to 10 pictures as one post, now or at a time.",
                {
                    "photos": {
                        "type": "array",
                        "items": text | {"description": photo},
                        "minItems": 2,
                        "maxItems": 10,
                    }
                }
                | words("Caption of the album")
                | _WHEN
                | _PAGE,
                with_files=self._album,
                required=("photos",),
                write=True,
                timeout=VIDEO_TIMEOUT,
            ),
            self._tool(
                "video",
                public + "Publish a video (up to 1 GB) or, with reel, a vertical Reel of 3 to 90 "
                "seconds. It shows after some minutes.",
                {
                    "video": text
                    | {"description": "Path of a video in the Brain, or an https address"},
                    "thumbnail": text
                    | {"description": "Cover: path of a .jpg or .png in the Brain, up to 10 MB"},
                    "reel": {"type": "boolean"},
                    "title": text,
                }
                | words("The words under the video")
                | _PAGE,
                with_files=self._video,
                required=("video",),
                write=True,
                timeout=VIDEO_TIMEOUT * 2,
            ),
            self._tool(
                "edit",
                public + "Replace the words of a post. Pictures and videos cannot be changed.",
                post_id | words("The new words, in full") | _PAGE,
                self._edit,
                required=("post_id", "message"),
                write=True,
            ),
            self._tool(
                "delete",
                public + "Delete a post, also a scheduled one, FOR GOOD. Facebook keeps no copy: "
                "only when the owner asked for exactly this post.",
                post_id | _PAGE,
                self._delete,
                required=("post_id",),
                write=True,
            ),
            self._tool(
                "reply",
                public + "Answer a comment (comment_id), or comment under a post (post_id).",
                {"comment_id": text | {"description": "From fb__comments"}}
                | post_id
                | words("The answer")
                | _PAGE,
                self._reply,
                required=("message",),
                write=True,
            ),
        ]
