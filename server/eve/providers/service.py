# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The Models page behind the API (EVE-100): cards, accounts, order of use, background model.

Shared by every Brain (one core service, ADR 0012). The page is where models are set up; the
environment only gives the first defaults, and ``eve secret set models.<card>.api_key`` stays
as a rescue: a key set that way shows up as the card's first account.

A key or token is tested before it is saved (the model list, which costs nothing; a tiny
message where there is no list) and never saved when the test fails. Values never leave the
secret store: the page sees the last four characters at most.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import ipaddress
import json
import logging
import re
import secrets as pysecrets
import socket
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError

from eve.core.config import Settings
from eve.core.db import Database, utcnow
from eve.core.errors import ConfigurationError, EveError, NotFoundError
from eve.providers import catalog
from eve.providers.base import (
    EFFORT_LEVELS,
    Message,
    Provider,
    ProviderError,
    ProviderRequest,
    ProviderUnavailableError,
    Role,
)
from eve.providers.build import build_provider
from eve.providers.chatgpt_auth import (
    ChatGPTSignIn,
    ChatGPTSignInState,
    ChatGPTTokens,
    SignInResult,
    TokenStore,
)
from eve.providers.claude_code import session_lost
from eve.providers.claude_login import ClaudeLogin, ClaudeSessions, LoginResult, LoginState
from eve.providers.claude_signin import ClaudeSignIn, SignInState
from eve.providers.failover import RestBook, rest_seconds
from eve.providers.http import check_base_url
from eve.providers.models import ModelsSettingRecord
from eve.providers.routing import (
    MAX_CUSTOM_MODELS,
    Account,
    AccountsOf,
    Background,
    Picks,
    Profile,
    RoutingDoc,
    card_setting,
    effective_order,
    provider_route,
)
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore

logger = logging.getLogger("eve.models")

T = TypeVar("T")
ROUTING = "routing"
#: How long a model list is reused before the provider is asked again.
LIST_TTL_S = 300
#: A list that could not be read is asked for again after this.
LIST_ERROR_TTL_S = 60
#: How long the chat page waits for a signed-in plan's model list before it shows the built-in
#: one (the read goes on in the background).
WARM_WAIT_S = 3.0
#: Automatic background picks: look at MAIN's list again after a day, retry a failure after
#: an hour, and do not rank a marketplace (OpenRouter lists hundreds).
AUTO_RECHECK_S = 24 * 3600
AUTO_RETRY_S = 3600
AUTO_MAX_MODELS = 60
AUTO_FIRST_DELAY_S = 120
AUTO_INTERVAL_S = 600
#: A local card that failed is tried again this often, and is back after this many answers
#: in a row ("ổn định", Trung's table (a) B2; every 2 minutes, 5 in a row: table (b) K2).
LOCAL_WATCH_S = 120
LOCAL_BACK_AFTER = 5
#: A token from ``claude setup-token`` lives a year; Eve cannot read the date from it, so it
#: counts from the day the token was saved (as ma_nguon-mau does).
TOKEN_DAYS = 365
#: From this many days before a plan token runs out, the bell reminds once a day (round 14 B1).
TOKEN_REMIND_DAYS = 7
#: How often the token-expiry reminder looks (it sends at most once a day per account).
REMIND_EVERY_S = 300
#: Never a notice about a missing backup token (owner 10/12/2026): it is the user's choice;
#: the account menu offers it, nothing else asks for it.
MAX_KEY_LENGTH = 4096
_PRINTABLE = re.compile(r"[\x21-\x7e]+")
_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}$")
_LABEL = re.compile(r"^[^\x00-\x1f\x7f]{0,40}$")
#: Hosts an address may never point at (cloud metadata services).
_BLOCKED_HOSTS = frozenset({"metadata.google.internal", "metadata", "instance-data"})
#: Cloud metadata services outside the link-local range (AWS over IPv6, Alibaba Cloud).
_BLOCKED_IPS = frozenset(
    {ipaddress.ip_address("fd00:ec2::254"), ipaddress.ip_address("100.100.100.200")}
)
TEST_PROMPT = "Reply with the single word OK."
#: How many names of the live list are tried when the built-in default is not there.
DEFAULT_PROBES = 3
#: Seconds one such try may take (a busy model must not hold the Models page).
DEFAULT_PROBE_S = 15.0


def _names_model(text: str, model: str) -> bool:
    """Whether ``text`` (a provider's error body) names ``model`` as a whole name."""
    return re.search(rf"(?<![\w.-]){re.escape(model)}(?![\w-]|\.\w)", text or "") is not None


def _name_parts(model: str) -> tuple[frozenset[str], tuple[float, ...]]:
    """``(words, version)`` of a model name: ``gemini-3.5-flash`` -> ({gemini, flash}, (3.5,))."""
    words: set[str] = set()
    version: list[float] = []
    for piece in re.split(r"[-_:/@ ]+", model.lower()):
        if re.fullmatch(r"\d+(\.\d+)?", piece):
            version.append(float(piece))
        elif piece:
            words.add(piece)
    return frozenset(words), tuple(version)


def nearest_models(default: str, listed: Sequence[str]) -> list[str]:
    """Names of ``listed`` that belong to the family of ``default`` (they have all its words),
    nearest first: the provider's own "-latest" name, then names without another word, then
    the others; the newest version first among equals. ``default`` itself is left out."""
    words, _ = _name_parts(default)
    ranked: list[tuple[int, tuple[float, ...], int, str]] = []
    for position, name in enumerate(listed):
        mine, version = _name_parts(name)
        if name == default or not words or not words <= mine:
            continue
        extra = mine - words
        rank = 0 if extra == {"latest"} else 1 if not extra else 1 + len(extra)
        ranked.append((rank, tuple(-v for v in version), position, name))
    return [name for *_, name in sorted(ranked)]


class ModelsSettingError(EveError):
    """A Models page setting was refused (bad card, account, model or level). ``details.reason``
    names what the owner can put right, for a line in their language (QA1-08)."""

    code = "invalid_models_setting"


class NoticeRequiredError(EveError):
    """The card asks the owner to acknowledge its notice before the first key (DeepSeek)."""

    code = "notice_required"


class KeyTestFailedError(EveError):
    """The key, token or address did not work, so nothing was saved. ``details.kind`` says
    why (``auth``, ``limit``, ``down``, ``request``, ``other``)."""

    status_code = 422
    code = "models_test_failed"


@dataclass(frozen=True)
class AccountView:
    """One account of a card as the page shows it. Never the value."""

    id: str
    label: str
    enabled: bool
    has_key: bool
    hint: str | None
    expires_at: date | None
    resting_until: float | None
    resting_kind: str | None
    #: Claude Code (M12 D2-17): signed in to claude.ai with a full session, its email and plan,
    #: and whether Claude refused that session (runs then use the token).
    session: bool = False
    email: str = ""
    plan: str = ""
    session_lost: bool = False


@dataclass(frozen=True)
class ModelList:
    """Models of a card: ``[{id, description}]``. ``live`` is false for the built-in list."""

    models: list[dict[str, str]]
    live: bool
    error: str | None = None
    fetched_at: float = 0.0


@dataclass(frozen=True)
class RoutingView:
    """One consistent read of the page, for routing a request."""

    doc: RoutingDoc
    connected: list[str]
    accounts: AccountsOf


def _clean_key(value: str) -> str:
    value = value.strip()
    if not value or len(value) > MAX_KEY_LENGTH:
        raise ModelsSettingError("the key is empty or too long", reason="key_length")
    # Keys and tokens are printable ASCII; anything else would end up in an HTTP header.
    if not _PRINTABLE.fullmatch(value):
        raise ModelsSettingError(
            "the key may only contain printable ASCII without spaces", reason="key_chars"
        )
    return value


def _origin(url: str | None) -> tuple[str, str, int | None] | None:
    """Scheme, host and port of an address (None when there is none)."""
    if not url:
        return None
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        port = None
    default = {"http": 80, "https": 443}.get(parts.scheme)
    return parts.scheme, (parts.hostname or "").lower().rstrip("."), port or default


def _hint(value: str) -> str | None:
    return value[-4:] if len(value) >= 12 else None


def check_endpoint(url: str) -> str:
    """Validate an address of Ollama or a gateway: http(s), no credentials, and never a
    link-local or cloud metadata address (SSRF). LAN and loopback stay allowed: Ollama
    usually runs on the LAN."""
    try:
        clean = check_base_url(url.strip(), allow_http=True)
    except ConfigurationError as exc:
        login = "@" in urlsplit(url.strip()).netloc
        reason = "address_login" if login else "address_form"
        raise ModelsSettingError(exc.message, reason=reason) from exc
    except ValueError:  # "http://[abc"
        raise ModelsSettingError("this address is not valid", reason="address_form") from None
    parts = urlsplit(clean)
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.query or parts.fragment:
        raise ModelsSettingError(
            "the address must not have a query or fragment", reason="address_query"
        )
    try:
        port = parts.port
    except ValueError:
        raise ModelsSettingError(
            "the port of this address is not valid", reason="address_port"
        ) from None
    if host in _BLOCKED_HOSTS or host.endswith(".internal"):
        raise ModelsSettingError("this address is not allowed", reason="address_blocked")
    try:
        infos = socket.getaddrinfo(host, port or 443, proto=socket.IPPROTO_TCP)
        addresses = {info[4][0] for info in infos}
    except (OSError, UnicodeError):
        addresses = set()  # resolved again when used; a name that does not resolve fails then
    with contextlib.suppress(ValueError):
        addresses.add(str(ipaddress.ip_address(host)))
    for raw in addresses:
        ip = ipaddress.ip_address(str(raw).split("%", 1)[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        if (
            ip.is_link_local
            or ip.is_multicast
            or ip.is_unspecified
            or ip.is_reserved
            or ip in _BLOCKED_IPS
        ):
            raise ModelsSettingError("this address is not allowed", reason="address_blocked")
    return clean


def signature(models: Sequence[dict[str, str]]) -> str:
    """Changes exactly when a model list changes (ids or descriptions)."""
    rows = sorted((m.get("id", ""), m.get("description", "")) for m in models)
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def auto_prompt(label: str, models: Sequence[dict[str, str]], main_model: str | None) -> str:
    """The question MAIN answers to choose the Automatic background picks."""
    lines = []
    for m in models:
        line = f"- {m['id']}"
        if m.get("description"):
            line += f" | {m['description']}"
        lines.append(line)
    return (
        "Eve is a self-hosted assistant. Besides chat it runs background work: turning a "
        "chat into memory notes, summaries, scheduled jobs that may use tools.\n"
        f'These are the models the provider "{label}" lists for this account, with the '
        "provider's own descriptions where it gives them.\n"
        f"The main chat model is: {main_model or '(the provider default)'}\n\n"
        "1. Put the chat models in order from lightest to heaviest, ending with the main chat "
        "model. Leave out anything heavier than the main model, anything that is not for "
        "chat (images, audio, embeddings, moderation) and anything you cannot place.\n"
        '2. "light": the lightest model that still follows instructions and returns short '
        "JSON reliably.\n"
        '3. "mid": a model cheaper than the main chat model when the list has one, reliable '
        "enough to carry out a job with several steps and tools on its own.\n"
        "Copy ids exactly as listed. Judge by the descriptions first, then by what you know "
        "for certain; do not guess from how a name sounds. When unsure, answer null: no pick "
        "is better than a wrong one.\n\n"
        "Models:\n" + "\n".join(lines) + "\n\n"
        'Answer with one JSON object only: {"ladder": ["<lightest>", "...", "<main>"], '
        '"light": "<id or null>", "mid": "<id or null>"}'
    )


def parse_picks(answer: str, models: Sequence[dict[str, str]]) -> dict[str, Any] | None:
    """``{light, mid, ladder}`` from MAIN's answer, or None when it is not the JSON asked for.

    An id the provider did not list is dropped, never repaired. With a ladder but no pick,
    the picks are read off the ladder (its first and middle rung); with picks but no ladder,
    the picks are the ladder.
    """
    ids = {m["id"] for m in models}
    start, end = answer.find("{"), answer.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(answer[start : end + 1])
    except ValueError:
        return None
    if not isinstance(data, dict) or not ({"light", "mid", "ladder"} & set(data)):
        return None
    picks = {}
    for tier in ("light", "mid"):
        value = data.get(tier)
        value = value.strip() if isinstance(value, str) else ""
        picks[tier] = value if value in ids else ""
    raw = data.get("ladder")
    ladder: list[str] = []
    for value in raw if isinstance(raw, list) else []:
        value = value.strip() if isinstance(value, str) else ""
        if value in ids and value not in ladder:
            ladder.append(value)
    if not ladder:
        ladder = list(dict.fromkeys(v for v in (picks["light"], picks["mid"]) if v))
    else:
        picks["light"] = picks["light"] if picks["light"] in ladder else ladder[0]
        picks["mid"] = picks["mid"] if picks["mid"] in ladder else ladder[len(ladder) // 2]
    if (
        picks["light"] in ladder
        and picks["mid"] in ladder
        and ladder.index(picks["light"]) > ladder.index(picks["mid"])
    ):
        picks["light"] = picks["mid"]  # "light" above "mid" contradicts the ladder
    return {**picks, "ladder": ladder}


class ModelsService:
    """Read and change the Models page; test keys; keep model lists and rest marks."""

    def __init__(
        self,
        settings: Settings,
        secrets: SecretStore,
        *,
        db: Database | None = None,
        audit: AuditLog | None = None,
        workspace: Path | None = None,
        clock: Callable[[], float] = time.time,
        signin: ClaudeSignIn | None = None,
        chatgpt_signin: ChatGPTSignIn | None = None,
        login: ClaudeLogin | None = None,
    ) -> None:
        self._settings = settings
        self._secrets = secrets
        self._db = db
        self._audit = audit
        self._clock = clock
        #: Claude Code's sandbox for tests and background picks (each Brain has its own).
        self.workspace = workspace or settings.data_dir / "provider-workspace" / "models"
        self.rest = RestBook(clock)
        self._lock = threading.RLock()
        self._memory: RoutingDoc | None = None
        self._lists: dict[str, ModelList] = {}
        #: A live-list read started for the chat page (``warm``), one per card.
        self._warming: dict[str, asyncio.Future[None]] = {}
        #: Answers in a row from each local card marked down.
        self._answers: dict[str, int] = {}
        #: Called with a local card once it answers again (each Brain tells its chats, B2).
        self.on_local_back: Callable[[str], None] | None = None
        #: "Kết nối Claude": ``claude setup-token`` run for the Claude Code card (part (c)).
        self.signin = signin or ClaudeSignIn()
        #: "Kết nối Claude" step 1 (M12 D2-17): the full claude.ai session of each account.
        self.sessions = (
            login.sessions if login else ClaudeSessions(settings.data_dir / "claude-sessions")
        )
        self.login = login or ClaudeLogin(self.sessions)
        with contextlib.suppress(OSError):
            self.sessions.clean()
        #: "Đăng nhập ChatGPT": the device-code sign-in of the ChatGPT card (M12 D2-11).
        self.chatgpt_signin = chatgpt_signin or ChatGPTSignIn()
        #: Called with the card, the account's name and the day a plan token runs out, once a
        #: day from :data:`TOKEN_REMIND_DAYS` before (the default Brain's bell).
        self.on_token_soon: Callable[[str, str, date], None] | None = None

    # -- the document ------------------------------------------------------------------------

    def _seed(self) -> RoutingDoc:
        """Before the page was ever saved: the environment's default card first."""
        return RoutingDoc(order=[self._settings.models_default])

    def doc(self) -> RoutingDoc:
        """The stored page, or the starting one. A copy: change it with :meth:`_change`."""
        return self._load(strict=False)

    def _load(self, *, strict: bool) -> RoutingDoc:
        if self._db is None:
            return (self._memory or self._seed()).model_copy(deep=True)
        with self._db.session() as session:
            row = session.get(ModelsSettingRecord, ROUTING)
            data = row.data if row is not None else None
        if data is None:
            return self._seed()
        try:
            return RoutingDoc.model_validate_json(data)
        except ValidationError:
            logger.error("models settings unreadable; using the defaults")
            if strict:
                # Saving now would replace every account and address with the defaults.
                raise ModelsSettingError(
                    "the stored Models settings cannot be read; restore them from a backup "
                    "before changing anything"
                ) from None
            return self._seed()

    def _store(self, doc: RoutingDoc, actor: str | None) -> None:
        data = doc.model_dump_json()
        if self._db is None:
            self._memory = doc
            return
        with self._db.session() as session:
            row = session.get(ModelsSettingRecord, ROUTING)
            if row is None:
                session.add(ModelsSettingRecord(name=ROUTING, data=data, updated_by=actor))
            else:
                row.data, row.updated_by = data, actor

    def _change(self, fn: Callable[[RoutingDoc], T], actor: str | None) -> T:
        with self._lock:
            doc = self._load(strict=True)
            result = fn(doc)
            self._store(doc, actor)
            return result

    def _record(self, action: str, actor: str | None, target: str, **details: Any) -> None:
        if self._audit is not None:
            self._audit.record(
                action, "success", actor=actor, target=target, details=details or None
            )

    # -- reading -----------------------------------------------------------------------------

    @staticmethod
    def spec(provider: str) -> catalog.CardSpec:
        """The card of ``provider``; unknown ids are refused."""
        spec = catalog.card(provider)
        if spec is None:
            raise NotFoundError(f"unknown provider {provider!r}")
        return spec

    def names(self) -> set[str]:
        """The secrets of the cards that are set: read once for a page or a request."""
        return {n for n in self._secrets.names() if n.startswith("models.")}

    def accounts(
        self, provider: str, doc: RoutingDoc | None = None, names: set[str] | None = None
    ) -> list[Account]:
        """Accounts of a card in their order. A first key set with ``eve secret set`` (no
        entry on the page yet) is listed as account ``main`` at the end."""
        spec = catalog.card(provider)
        if spec is None:
            return []
        doc = doc if doc is not None else self.doc()
        names = names if names is not None else self.names()
        listed = list(doc.accounts.get(provider, []))
        if not any(a.id == catalog.MAIN_ACCOUNT for a in listed) and spec.secret_main in names:
            listed.append(Account(id=catalog.MAIN_ACCOUNT))
        return listed

    def endpoint(self, provider: str, doc: RoutingDoc | None = None) -> str | None:
        """The address of Ollama or a gateway card."""
        doc = doc if doc is not None else self.doc()
        value = doc.endpoints.get(provider)
        if not value and provider == "ollama":
            value = self._settings.ollama_base_url
        return value or None

    def model_key(self, provider: str, model: str | None, doc: RoutingDoc | None = None) -> str:
        """The model a step really runs, for resting links: the step's own, the card's
        pick or the card's default."""
        if model:
            return model
        return self.default_for(provider, doc)

    def _rest_until(self, provider: str, account: str | None, model: str) -> float:
        rest = self.rest.resting(provider, account or "-", model)
        return rest.until if rest else 0.0

    def usable(
        self,
        provider: str,
        doc: RoutingDoc | None = None,
        names: set[str] | None = None,
        model: str | None = None,
    ) -> list[tuple[str | None, float]]:
        """``(account, rest-until)`` of every account that can run ``model`` (the card's model
        when None), in the card's order. A keyless card (Ollama, a gateway without key) has
        one entry with account None."""
        spec = catalog.card(provider)
        if spec is None:
            return []
        doc = doc if doc is not None else self.doc()
        names = names if names is not None else self.names()
        key = self.model_key(provider, model, doc)
        if spec.endpoint:
            if not self.endpoint(provider, doc):
                return []
            if spec.id == "ollama" or (spec.key_optional and spec.secret_main not in names):
                return [(None, self._rest_until(provider, None, key))]
        return [
            (a.id, self._rest_until(provider, a.id, key))
            for a in self.accounts(provider, doc, names)
            if a.enabled and (spec.secret_for(a.id) in names or self._signed_in(spec, a))
        ]

    def usable_keys(self, provider: str) -> list[tuple[str | None, float]]:
        """Like :meth:`usable`, for work that does not run the card's chat model (speech to
        text): a chat model that is not there (kind ``model``) says nothing about the key, so
        its rest does not count."""
        key = self.model_key(provider, None)
        out: list[tuple[str | None, float]] = []
        for account, until in self.usable(provider):
            rest = self.rest.resting(provider, account or "-", key) if until else None
            out.append((account, 0.0 if rest is not None and rest.kind == "model" else until))
        return out

    def _signed_in(self, spec: catalog.CardSpec, account: Account) -> bool:
        """A Claude Code account with its claude.ai session on disk (M12 D2-17)."""
        return (
            account.session
            and spec.kind == catalog.PLAN
            and not spec.oauth
            and self.sessions.has(account.id)
        )

    def session_dir(self, provider: str, account: str | None) -> Path | None:
        """The claude.ai session folder of a Claude Code account, None when it has none."""
        if account is None:
            return None
        spec = self.spec(provider)
        for a in self.accounts(provider):
            if a.id == account and self._signed_in(spec, a):
                return self.sessions.folder(account)
        return None

    def connected(self, doc: RoutingDoc | None = None, names: set[str] | None = None) -> list[str]:
        """Cards that can answer now, in catalog order."""
        doc = doc if doc is not None else self.doc()
        names = names if names is not None else self.names()
        return [c.id for c in catalog.CARDS if self.usable(c.id, doc, names)]

    def view(self) -> RoutingView:
        """One read of the page and the secret names, for routing a request."""
        doc = self.doc()
        names = self.names()
        connected = self.connected(doc, names)
        cache: dict[tuple[str, str | None], list[tuple[str | None, float]]] = {}

        def accounts(provider: str, model: str | None = None) -> list[tuple[str | None, float]]:
            if (provider, model) not in cache:
                cache[(provider, model)] = self.usable(provider, doc, names, model)
            return cache[(provider, model)]

        return RoutingView(doc, connected, accounts)

    def order(self) -> list[str]:
        """The order of use now: MAIN first."""
        doc = self.doc()
        return effective_order(doc.order, self.connected(doc))

    def credential(self, provider: str, account: str | None) -> str | None:
        """The key or token of an account (None for keyless cards)."""
        if account is None:
            return None
        try:
            return self._secrets.get(self.spec(provider).secret_for(account))
        except NotFoundError:
            # A Claude Code account signed in with its session only has no token yet.
            if self.session_dir(provider, account) is not None:
                return None
            raise

    def account_views(
        self, provider: str, doc: RoutingDoc | None = None, names: set[str] | None = None
    ) -> list[AccountView]:
        """Accounts of a card for the page: hint of the value, rest state."""
        spec = self.spec(provider)
        doc = doc if doc is not None else self.doc()
        names = names if names is not None else self.names()
        out: list[AccountView] = []
        for account in self.accounts(provider, doc, names):
            secret = spec.secret_for(account.id)
            hint = None
            if secret in names and not spec.oauth:
                with contextlib.suppress(Exception):
                    hint = _hint(self._secrets.get(secret))
            rest = self.rest.resting(provider, account.id)
            if rest is not None and rest.kind == "model":
                # A model that is not there says nothing about the key (QA2-003): the account
                # shows it only while it is the model the card runs now.
                rest = self.rest.resting(provider, account.id, self.model_key(provider, None, doc))
                if rest is None:
                    rest = self.rest.resting(provider, account.id, kinds_but="model")
            signed = self._signed_in(spec, account)
            out.append(
                AccountView(
                    id=account.id,
                    label=account.label,
                    enabled=account.enabled,
                    has_key=secret in names,
                    hint=hint,
                    expires_at=account.expires_at,
                    resting_until=rest.until if rest else None,
                    resting_kind=rest.kind if rest else None,
                    session=signed,
                    email=account.email if signed else "",
                    plan=account.plan if signed else "",
                    session_lost=signed and session_lost(self.sessions.folder(account.id)),
                )
            )
        return out

    def build(
        self,
        provider: str,
        account: str | None,
        *,
        model: str | None = None,
        workspace: Path | None = None,
    ) -> Provider:
        """A provider for one account of a card. A signed-in plan (ChatGPT) with nothing picked
        runs the account's own default from its live list, not a built-in name (M12)."""
        spec = catalog.card(provider)
        if not model and spec is not None and spec.oauth:
            model = self.default_for(provider) or None
        return build_provider(
            self._settings,
            provider,
            credential=self.credential(provider, account),
            endpoint=self.endpoint(provider),
            workspace=workspace or self.workspace,
            model=model,
            token_store=self.token_store(provider, account),
            session_dir=self.session_dir(provider, account),
        )

    def token_store(self, provider: str, account: str | None) -> TokenStore | None:
        """Where a ChatGPT sign-in saves the tokens it refreshes (None for other cards).

        A refreshed pair is written only while the account still exists, so an account removed
        during a call is not brought back."""
        spec = catalog.card(provider)
        if spec is None or not spec.oauth or account is None:
            return None
        name = spec.secret_for(account)

        def read() -> str | None:
            try:
                return self._secrets.get(name)
            except NotFoundError:
                return None

        def write(value: str, expected: str | None) -> bool:
            # Under the page's lock, like a sign-in saved again (_save_chatgpt): compare, then
            # swap, so an older chain never replaces a newer sign-in or a removed account.
            with self._lock:
                if expected is None or name not in self.names():
                    return False
                if self._secrets.get(name) != expected:
                    return False
                self._secrets.set(name, value, actor="eve")
                return True

        return TokenStore(key=name, read=read, write=write)

    def note_failure(
        self,
        provider: str,
        account: str | None,
        error: ProviderError,
        model: str | None = None,
    ) -> float:
        """Rest the link (model on account) that failed with ``error``; returns the seconds
        (0: no rest). A step without a model rests the one its provider really asked: the
        card's pick may have changed, or be another one (QA1-06)."""
        seconds = rest_seconds(error)
        if catalog.card(provider) is None:
            key = model or ""
        else:
            key = self.model_key(provider, model or error.model or None)
        self.rest.rest(provider, account or "-", key, seconds, error.kind)
        if seconds:
            logger.info(
                "models account resting",
                extra={"provider": provider, "kind": error.kind, "seconds": int(seconds)},
            )
        return seconds

    # -- model lists -------------------------------------------------------------------------

    def _with_extras(self, provider: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
        doc = self.doc()
        ids = {r["id"] for r in rows}
        extra = [*doc.custom_models.get(provider, [])]
        mine = (doc.profiles.get(provider) or Profile()).model
        if mine:
            extra.append(mine)
        for model in extra:
            if model not in ids:
                rows.append({"id": model, "description": ""})
                ids.add(model)
        return rows

    def live_models(self, provider: str) -> list[str] | None:
        """The card's models as its provider last listed them (the account's own default
        first), or None when no live list was read yet. Never asks the provider."""
        cached = self._lists.get(provider)
        if cached is None or not cached.live or not cached.models:
            return None
        return [row["id"] for row in cached.models]

    def default_for(self, provider: str, doc: RoutingDoc | None = None) -> str:
        """The model a card runs when nothing is picked: the owner's pick on the card, else for
        a signed-in plan (ChatGPT) the account's own first model from the live list (M12: a
        Free account may not use the built-in default), else the built-in default."""
        doc = doc if doc is not None else self.doc()
        mine = card_setting(doc, provider).model
        if mine:
            return mine
        spec = catalog.card(provider)
        if spec is not None and spec.oauth:
            live = self.live_models(provider)
            if live:
                return live[0]
        return catalog.default_model(self._settings, provider)

    async def warm(self, provider: str) -> None:
        """Read a signed-in plan's live list once if none is held yet (the chat page asks, so
        its model picker and default follow the account after a restart). Never raises."""
        spec = catalog.card(provider)
        if spec is None or not spec.oauth or not spec.live_list:
            return
        cached = self._lists.get(provider)
        if cached is not None:
            ttl = LIST_TTL_S if cached.error is None else LIST_ERROR_TTL_S
            if self._clock() - cached.fetched_at < ttl:
                return
        # One read at a time per card; the page waits at most WARM_WAIT_S for it and gets the
        # built-in list meanwhile, while the read goes on and fills the copy for the next load.
        task = self._warming.get(provider)
        if task is None or task.done():
            task = asyncio.ensure_future(self._warm_read(provider))
            self._warming[provider] = task
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(asyncio.shield(task), WARM_WAIT_S)

    async def _warm_read(self, provider: str) -> None:
        try:
            await self.models(provider)
        except Exception:  # the built-in list stays; the Models page says why
            logger.warning("model list could not be read", extra={"provider": provider})

    def _builtin(self, provider: str) -> list[dict[str, str]]:
        return [
            {"id": m, "description": ""} for m in catalog.builtin_models(self._settings, provider)
        ]

    async def models(self, provider: str, *, refresh: bool = False) -> ModelList:
        """Models of a card: the provider's live list (kept five minutes), or the built-in
        list when it cannot be read. The model picked on the card is always in it."""
        spec = self.spec(provider)
        now = self._clock()
        cached = self._lists.get(provider)
        if cached is not None and not refresh:
            ttl = LIST_TTL_S if cached.error is None else LIST_ERROR_TTL_S
            if now - cached.fetched_at < ttl:
                return ModelList(
                    self._with_extras(provider, list(cached.models)),
                    cached.live,
                    cached.error,
                    cached.fetched_at,
                )
        result = ModelList(self._builtin(provider), live=False, fetched_at=now)
        accounts = await asyncio.to_thread(self.usable, provider)
        awake = [a for a, until in accounts if not until] or [a for a, _ in accounts]
        if spec.live_list and accounts:
            try:
                built = await asyncio.to_thread(self.build, provider, awake[0])
                listed = await built.list_models()  # type: ignore[attr-defined]
                result = ModelList(listed, live=True, fetched_at=now)
            except EveError as exc:
                kind = getattr(exc, "kind", None) or exc.code
                result = ModelList(result.models, live=False, error=kind, fetched_at=now)
            except (httpx.HTTPError, OSError, ValueError):
                # Unreachable host or a body that is not the JSON promised.
                logger.warning("model list unreadable", extra={"provider": provider})
                result = ModelList(result.models, live=False, error="down", fetched_at=now)
        self._lists[provider] = result
        return ModelList(
            self._with_extras(provider, list(result.models)),
            result.live,
            result.error,
            result.fetched_at,
        )

    # -- tests -------------------------------------------------------------------------------

    async def check(
        self,
        provider: str,
        *,
        credential: str | None,
        endpoint: str | None,
        model: str | None = None,
        actor: str | None = None,
        account: str | None = None,
        session_dir: Path | None = None,
    ) -> list[dict[str, str]]:
        """Test a key, token or address without saving it; returns the model list when the
        provider has one. Raises :class:`KeyTestFailedError` with the reason. A failed test is
        not logged, as in ma_nguon-mau (Trung, table (a) A2). ``account``: the saved account
        being tested again, so a ChatGPT sign-in can keep the tokens it refreshes."""
        del actor  # kept for the callers; nothing is recorded for a test
        return await self._check(
            provider,
            credential=credential,
            endpoint=endpoint,
            model=model,
            token_store=self.token_store(provider, account),
            session_dir=session_dir,
        )

    async def _check(
        self,
        provider: str,
        *,
        credential: str | None,
        endpoint: str | None,
        model: str | None = None,
        token_store: TokenStore | None = None,
        session_dir: Path | None = None,
    ) -> list[dict[str, str]]:
        spec = self.spec(provider)
        try:
            built = build_provider(
                self._settings,
                provider,
                credential=credential,
                endpoint=endpoint,
                workspace=self.workspace,
                model=model,
                token_store=token_store,
                session_dir=session_dir,
            )
        except ProviderUnavailableError as exc:
            raise KeyTestFailedError(exc.message, kind="request") from exc
        if spec.live_list:
            try:
                listed = await built.list_models()  # type: ignore[attr-defined]
                return list(listed)
            except ProviderError as exc:
                no_list = spec.kind == catalog.GATEWAY and exc.details.get("status") in {404, 405}
                # ChatGPT (as in ma_nguon-mau): a model list that fails for any reason but a
                # refused sign-in is not a failed test; one short answer decides instead.
                no_list = no_list or (spec.oauth and exc.kind != "auth")
                if not no_list:
                    raise KeyTestFailedError(exc.message, kind=exc.kind) from exc
            except (httpx.HTTPError, OSError) as exc:
                raise KeyTestFailedError(f"could not reach {spec.label}", kind="down") from exc
            except ValueError as exc:
                if not spec.oauth:
                    raise KeyTestFailedError(
                        f"{spec.label} did not answer with a model list", kind="other"
                    ) from exc
        chosen = model or (self.doc().profiles.get(provider) or Profile()).model
        chosen = chosen or self.default_for(provider) or None
        if spec.kind == catalog.GATEWAY and not chosen:
            raise KeyTestFailedError(
                "this gateway has no model list: type the name of a model first", kind="request"
            )
        try:
            await built.complete(
                ProviderRequest(
                    messages=[Message(Role.USER, TEST_PROMPT)], model=chosen, max_tokens=16
                )
            )
        except ProviderError as exc:
            raise KeyTestFailedError(exc.message, kind=exc.kind) from exc
        return []

    # -- changing accounts -------------------------------------------------------------------

    def _new_account_id(
        self, existing: Sequence[Account], names: set[str], spec: catalog.CardSpec
    ) -> str:
        if spec.secret_main not in names and not any(
            a.id == catalog.MAIN_ACCOUNT for a in existing
        ):
            return catalog.MAIN_ACCOUNT
        taken = {a.id for a in existing}
        while True:
            candidate = "".join(
                pysecrets.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(8)
            )
            if candidate not in taken and candidate != catalog.MAIN_ACCOUNT:
                return candidate

    def _refuse_twice(
        self, provider: str, value: str, doc: RoutingDoc, *, but: str | None = None
    ) -> None:
        """One key once on a card (owner, 23/12/2026); another card may hold the same one."""
        spec, names = self.spec(provider), self.names()
        for account in self.accounts(provider, doc, names):
            name = spec.secret_for(account.id)
            if account.id == but or name not in names:
                continue
            if pysecrets.compare_digest(self._secrets.get(name).encode(), value.encode()):
                raise ModelsSettingError("this key is already on the card", reason="key_on_card")

    async def connect(
        self,
        provider: str,
        value: str,
        *,
        label: str = "",
        expires_at: date | None = None,
        ack: bool = False,
        actor: str | None = None,
    ) -> AccountView:
        """Add a key or plan token to a card after testing it. A card with a notice (DeepSeek)
        needs ``ack`` the first time; the acknowledgement is recorded in the audit log."""
        spec = self.spec(provider)
        if spec.id == "ollama":
            raise ModelsSettingError("Ollama has no key: set its address instead")
        if spec.oauth:
            raise ModelsSettingError(f"{spec.label} has no key: sign in with the account instead")
        if not _LABEL.fullmatch(label):
            raise ModelsSettingError("the name is too long or has control characters")
        value = _clean_key(value)
        doc = await asyncio.to_thread(self.doc)
        names = await asyncio.to_thread(self.names)
        existing = await asyncio.to_thread(self.accounts, provider, doc, names)
        if spec.notice and provider not in doc.acks and not ack:
            raise NoticeRequiredError("read and acknowledge the notice of this card first")
        if not spec.multi and existing:
            raise ModelsSettingError("this card holds one key: change that key instead")
        if spec.endpoint and not self.endpoint(provider, doc):
            raise ModelsSettingError("set the address of this card first")
        await asyncio.to_thread(self._refuse_twice, provider, value, doc)
        await self.check(
            provider, credential=value, endpoint=self.endpoint(provider, doc), actor=actor
        )
        return await asyncio.to_thread(
            self._save_account, provider, value, label, expires_at, ack, actor
        )

    async def settle_default(self, provider: str, account: str | None) -> str | None:
        """Make sure a key card with nothing picked on it runs a model its account really
        has (v0.1.28, QA2-003: Google answers 404 for the built-in default with a new key,
        although its model list still names it).

        One short answer is asked of the built-in default. Only when the provider says that
        model is not there (kind ``model``) other names of the live list are tried: the one
        the provider's answer names instead, then the nearest names, at most
        :data:`DEFAULT_PROBES`. The first that answers becomes the card's model.
        Returns that model, or None when nothing changed. Never raises: the key itself was
        tested before."""
        spec = catalog.card(provider)
        if spec is None or not spec.live_list or spec.oauth or spec.endpoint:
            return None
        doc = await asyncio.to_thread(self.doc)
        if card_setting(doc, provider).model:
            return None
        default = catalog.default_model(self._settings, provider)
        if not default:
            return None
        try:
            failed = await self._answers_on(provider, account, default)
            if failed is None or failed.kind != "model":
                return None
            listing = await self.models(provider, refresh=True)
            if not listing.live:
                return None
            names = [row["id"] for row in listing.models if row.get("id")]
            # The provider's own word first: Google's 404 names the model to use instead.
            named = [n for n in names if n != default and _names_model(failed.body, n)]
            named.sort(key=len, reverse=True)  # "x-flash-lite" before the "x-flash" inside it
            tries = list(dict.fromkeys([*named, *nearest_models(default, names)]))
            for candidate in tries[:DEFAULT_PROBES]:
                got = await self._answers_on(provider, account, candidate)
                # A name the provider itself gave is taken even when it is busy right now.
                if got is None or (candidate in named and got.kind in {"down", "limit"}):
                    break
            else:
                return None
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("default model check failed", extra={"provider": provider})
            return None

        def apply(doc: RoutingDoc) -> None:
            mine = doc.profiles.get(provider) or Profile()
            if not mine.model:
                doc.profiles[provider] = mine.model_copy(update={"model": candidate})

        await asyncio.to_thread(self._change, apply, "eve:auto")
        self.rest.wake(provider, account)
        self._record("models.default", "eve:auto", provider, model=candidate, instead_of=default)
        logger.info(
            "models default replaced",
            extra={"provider": provider, "model": candidate, "instead_of": default},
        )
        return candidate

    async def _answers_on(
        self, provider: str, account: str | None, model: str
    ) -> ProviderError | None:
        """None when ``model`` gives one short answer on this account in time, else why not."""
        try:
            built = await asyncio.to_thread(self.build, provider, account, model=model)
            await asyncio.wait_for(
                built.complete(
                    ProviderRequest(
                        messages=[Message(Role.USER, TEST_PROMPT)],
                        model=model,
                        max_tokens=16,
                        effort="off",
                    )
                ),
                DEFAULT_PROBE_S,
            )
        except ProviderError as exc:
            return exc
        except (EveError, TimeoutError, httpx.HTTPError, OSError):
            return ProviderError("the model did not answer", kind="down")
        return None

    def _save_account(
        self,
        provider: str,
        value: str,
        label: str,
        expires_at: date | None,
        ack: bool,
        actor: str | None,
    ) -> AccountView:
        spec = self.spec(provider)

        def add(doc: RoutingDoc) -> str:
            names = self.names()
            accounts = self.accounts(provider, doc, names)
            # Checked again under the lock: another request may have added one meanwhile.
            if not spec.multi and accounts:
                raise ModelsSettingError("this card holds one key: change that key instead")
            self._refuse_twice(provider, value, doc)
            account_id = self._new_account_id(accounts, names, spec)
            self._secrets.set(spec.secret_for(account_id), value, actor=actor)
            accounts.append(
                Account(id=account_id, label=label, added_at=utcnow(), expires_at=expires_at)
            )
            doc.accounts[provider] = accounts
            if ack and spec.notice and provider not in doc.acks:
                doc.acks[provider] = utcnow()
                self._record("models.notice_ack", actor, provider)
            if provider not in doc.order:
                doc.order.append(provider)  # a new card joins the end of the order of use
            return account_id

        account_id = self._change(add, actor)
        self.rest.wake(provider, account_id)
        self._lists.pop(provider, None)
        self._record("models.connect", actor, provider, account=account_id)
        return next(a for a in self.account_views(provider) if a.id == account_id)

    async def change_key(
        self,
        provider: str,
        account: str,
        value: str,
        *,
        expires_at: date | None = None,
        ack: bool = False,
        actor: str | None = None,
    ) -> AccountView:
        """Replace the key or token of one account after testing the new one. A card with a
        notice that was never acknowledged (its key came from ``eve secret set``) needs ``ack``
        here too, as when connecting it."""
        spec = self.spec(provider)
        if spec.oauth:
            raise ModelsSettingError(f"{spec.label} has no key: sign in with the account again")
        value = _clean_key(value)
        doc = await asyncio.to_thread(self.doc)
        if not any(a.id == account for a in await asyncio.to_thread(self.accounts, provider, doc)):
            raise NotFoundError("unknown account")
        if spec.notice and provider not in doc.acks and not ack:
            raise NoticeRequiredError("read and acknowledge the notice of this card first")
        # The account's own key again only makes sense with a new day it runs out.
        own = account if expires_at else None
        await asyncio.to_thread(self._refuse_twice, provider, value, doc, but=own)
        await self.check(provider, credential=value, endpoint=self.endpoint(provider), actor=actor)

        def replace(doc: RoutingDoc) -> None:
            accounts = self.accounts(provider, doc)
            self._refuse_twice(provider, value, doc, but=own)
            self._secrets.set(spec.secret_for(account), value, actor=actor)
            if ack and spec.notice and provider not in doc.acks:
                doc.acks[provider] = utcnow()
                self._record("models.notice_ack", actor, provider)
            doc.accounts[provider] = [
                a.model_copy(update={"expires_at": expires_at})
                if a.id == account and expires_at
                else a
                for a in accounts
            ]

        await asyncio.to_thread(self._change, replace, actor)
        self.rest.wake(provider, account)
        self._lists.pop(provider, None)
        self._record("models.key_change", actor, provider, account=account)
        return next(a for a in self.account_views(provider) if a.id == account)

    def update_account(
        self,
        provider: str,
        account: str,
        *,
        enabled: bool | None = None,
        label: str | None = None,
        actor: str | None = None,
    ) -> AccountView:
        """Switch an account off or on, or rename it."""
        if label is not None and not _LABEL.fullmatch(label):
            raise ModelsSettingError("the name is too long or has control characters")

        def update(doc: RoutingDoc) -> None:
            accounts = self.accounts(provider, doc)
            if not any(a.id == account for a in accounts):
                raise NotFoundError("unknown account")
            changes: dict[str, Any] = {}
            if enabled is not None:
                changes["enabled"] = enabled
            if label is not None:
                changes["label"] = label
            doc.accounts[provider] = [
                a.model_copy(update=changes) if a.id == account else a for a in accounts
            ]

        self.spec(provider)
        self._change(update, actor)
        self._record("models.account", actor, provider, account=account, enabled=enabled)
        return next(a for a in self.account_views(provider) if a.id == account)

    def remove_account(self, provider: str, account: str, *, actor: str | None = None) -> None:
        """Remove one account and its secret. The last one takes the card out of the order."""
        spec = self.spec(provider)

        def remove(doc: RoutingDoc) -> None:
            accounts = self.accounts(provider, doc)
            if not any(a.id == account for a in accounts):
                raise NotFoundError("unknown account")
            secret = spec.secret_for(account)
            if secret in self.names():
                self._forget_codex(provider, secret)
                self._secrets.delete(secret, actor=actor)
            self.sessions.remove(account)
            doc.accounts[provider] = [a for a in accounts if a.id != account]
            if not self.usable(provider, doc):
                doc.order = [p for p in doc.order if p != provider]

        self._change(remove, actor)
        self.rest.wake(provider, account)
        self._lists.pop(provider, None)
        self._record("models.disconnect", actor, provider, account=account)

    def _forget_codex(self, provider: str, secret: str) -> None:
        """Signing a ChatGPT account out also clears its Codex folder (v0.0.3 Đợt 5, 5C)."""
        if provider != "chatgpt":
            return
        from eve.providers.codex_run import forget_account

        try:
            tokens = ChatGPTTokens.loads(self._secrets.get(secret))
        except (NotFoundError, ValueError):
            return
        try:
            forget_account(self._settings.data_dir / "codex", tokens)
        except OSError:
            logger.warning("could not clear the Codex folder of a ChatGPT account")

    def disconnect(self, provider: str, *, actor: str | None = None) -> None:
        """Disconnect a whole card ("Ngắt kết nối" in a card's menu, as in ma_nguon-mau): every
        key or token goes, and the card leaves the order of use. Ollama and the gateways also
        forget their address. A notice once acknowledged stays acknowledged."""
        spec = self.spec(provider)
        if spec.endpoint:
            self.remove_endpoint(provider, actor=actor)
            self.rest.wake(provider)
            return

        def apply(doc: RoutingDoc) -> None:
            names = self.names()
            for account in self.accounts(provider, doc, names):
                secret = spec.secret_for(account.id)
                if secret in names:
                    self._forget_codex(provider, secret)
                    self._secrets.delete(secret, actor=actor)
                self.sessions.remove(account.id)
            doc.accounts.pop(provider, None)
            doc.order = [p for p in doc.order if p != provider]

        self._change(apply, actor)
        self.rest.wake(provider)
        self._lists.pop(provider, None)
        self._record("models.disconnect", actor, provider, account="all")

    def wake(self, provider: str, *, actor: str | None = None) -> None:
        """ "Dùng lại ngay": forget the rests of every key of a card, so the next question
        tries it again (ma_nguon-mau's "retry now")."""
        self.spec(provider)
        self.rest.wake(provider)
        self._record("models.wake", actor, provider)

    # -- Kết nối Claude (part (c), round 14 B1) ---------------------------------------------

    def _plan_card(self, provider: str) -> catalog.CardSpec:
        spec = self.spec(provider)
        if spec.kind != "plan" or spec.oauth:
            raise ModelsSettingError("only the Claude Code card signs in to Claude")
        return spec

    async def signin_start(
        self,
        provider: str,
        *,
        account: str | None = None,
        label: str = "",
        actor: str | None = None,
    ) -> tuple[str, str]:
        """Run ``claude setup-token`` and return the sign-in's id and its claude.ai link. With
        ``account`` the token it gives replaces that account's ("Lấy token mới"); without, it
        adds one."""
        self._plan_card(provider)
        if not _LABEL.fullmatch(label):
            raise ModelsSettingError("the name is too long or has control characters")
        if account is not None and not any(
            a.id == account for a in await asyncio.to_thread(self.accounts, provider)
        ):
            raise NotFoundError("unknown account")
        run, link = await asyncio.to_thread(self.signin.start, account=account, label=label)
        self._record("models.signin_start", actor, provider, account=account or "new")
        return run, link

    async def signin_code(
        self, provider: str, code: str, run: str, *, actor: str | None = None
    ) -> AccountView:
        """Type the code claude.ai showed into the command; the token it prints is tested and
        saved like a pasted one, good for :data:`TOKEN_DAYS` days."""
        self._plan_card(provider)
        token, account, label = await asyncio.to_thread(self.signin.send_code, code, run)
        expires = utcnow().date() + timedelta(days=TOKEN_DAYS)
        if account is None:
            return await self.connect(provider, token, label=label, expires_at=expires, actor=actor)
        return await self.change_key(provider, account, token, expires_at=expires, actor=actor)

    def signin_state(self, provider: str, run: str | None = None) -> SignInState:
        self._plan_card(provider)
        return self.signin.state(run)

    def signin_stop(self, provider: str, run: str | None = None) -> None:
        self._plan_card(provider)
        self.signin.stop(run)

    # -- Kết nối Claude, step 1: the full claude.ai session (M12 D2-17) ----------------------

    async def login_start(
        self,
        provider: str,
        *,
        account: str | None = None,
        label: str = "",
        actor: str | None = None,
    ) -> tuple[str, str]:
        """Run ``claude auth login --claudeai`` and return the sign-in's id and its claude.ai
        link. With ``account`` the session it gives replaces that account's ("Đổi tài khoản
        claude.ai"); without, it adds an account."""
        self._plan_card(provider)
        if not _LABEL.fullmatch(label):
            raise ModelsSettingError("the name is too long or has control characters")
        if account is not None and not any(
            a.id == account for a in await asyncio.to_thread(self.accounts, provider)
        ):
            raise NotFoundError("unknown account")
        run, link = await asyncio.to_thread(self.login.start, account=account, label=label)
        self._record("models.login_start", actor, provider, account=account or "new")
        return run, link

    async def login_code(
        self, provider: str, code: str, run: str, *, actor: str | None = None
    ) -> AccountView:
        """Type the code claude.ai showed into the sign-in; once the session is saved and
        answers a short test, it becomes the account's (a new one, or the one signed in
        again). The page then runs step 2 (the backup token) for that account."""
        self._plan_card(provider)
        result = await asyncio.to_thread(self.login.send_code, code, run)
        return await self._keep_login(provider, result, actor)

    async def _keep_login(
        self, provider: str, result: LoginResult, actor: str | None
    ) -> AccountView:
        """Test a finished sign-in, then save it as the account's."""
        try:
            await self.check(
                provider, credential=None, endpoint=None, actor=actor, session_dir=result.folder
            )
            account = await asyncio.to_thread(self._save_session, provider, result, actor)
        except BaseException:
            await asyncio.to_thread(self.login.drop, result)
            raise
        return next(a for a in self.account_views(provider) if a.id == account)

    async def login_window_start(self, provider: str, *, actor: str | None = None) -> str:
        """Eve for Windows: Claude Code signs in in its own window (ADR 0029)."""
        self._plan_card(provider)
        run = await asyncio.to_thread(self.login.start_window)
        self._record("models.login_start", actor, provider, account="new")
        return run

    async def login_window_state(
        self, provider: str, run: str, *, actor: str | None = None
    ) -> LoginState:
        """Whether that window is still open; when it closed with a session, save it."""
        self._plan_card(provider)
        result = await asyncio.to_thread(self.login.finish_window, run)
        if result is None:
            return LoginState("waiting", run=run)
        account = await self._keep_login(provider, result, actor)
        return LoginState("done", account=account.id, run=run)

    def _save_session(self, provider: str, result: LoginResult, actor: str | None) -> str:
        spec = self.spec(provider)

        def save(doc: RoutingDoc) -> str:
            names = self.names()
            accounts = self.accounts(provider, doc, names)
            if result.account is None:
                account_id = self._new_account_id(accounts, names, spec)
                accounts.append(
                    Account(
                        id=account_id,
                        label=result.label,
                        added_at=utcnow(),
                        session=True,
                        email=result.email,
                        plan=result.plan,
                    )
                )
            else:
                account_id = result.account
                if not any(a.id == account_id for a in accounts):
                    raise NotFoundError("unknown account")
                signed = {"session": True, "email": result.email, "plan": result.plan}
                accounts = [
                    a.model_copy(update=signed) if a.id == account_id else a for a in accounts
                ]
            doc.accounts[provider] = accounts
            if provider not in doc.order:
                doc.order.append(provider)
            return account_id

        account_id = self._change(save, actor)
        # Moved only once the page is saved, so a failed save leaves no session behind.
        self.sessions.adopt(result.folder, account_id)
        self.rest.wake(provider, account_id)
        self._lists.pop(provider, None)
        self._record(
            "models.login" if result.account else "models.connect",
            actor,
            provider,
            account=account_id,
            via="claude.ai",
        )
        return account_id

    def login_state(self, provider: str, run: str | None = None) -> LoginState:
        self._plan_card(provider)
        return self.login.state(run)

    def login_stop(self, provider: str, run: str | None = None) -> None:
        self._plan_card(provider)
        self.login.stop(run)

    # -- Đăng nhập ChatGPT (M12 D2-11) -------------------------------------------------------

    def _oauth_card(self, provider: str) -> catalog.CardSpec:
        spec = self.spec(provider)
        if not spec.oauth:
            raise ModelsSettingError("only the ChatGPT card signs in to ChatGPT")
        return spec

    async def chatgpt_start(
        self,
        provider: str,
        *,
        account: str | None = None,
        label: str = "",
        actor: str | None = None,
    ) -> ChatGPTSignInState:
        """Ask OpenAI for a sign-in code. With ``account`` the sign-in replaces that account's
        tokens ("Đăng nhập lại"); without, it adds an account."""
        self._oauth_card(provider)
        if not _LABEL.fullmatch(label):
            raise ModelsSettingError("the name is too long or has control characters")
        if account is not None and not any(
            a.id == account for a in await asyncio.to_thread(self.accounts, provider)
        ):
            raise NotFoundError("unknown account")
        started = await self.chatgpt_signin.start(account=account, label=label)
        self._record("models.signin_start", actor, provider, account=account or "new")
        return started

    async def chatgpt_state(
        self, provider: str, run: str | None = None, *, actor: str | None = None
    ) -> ChatGPTSignInState:
        """Look whether the owner typed the code; once they did, the tokens are saved (as a
        new account, or over the account being signed in again) and the state is ``done``."""
        self._oauth_card(provider)
        if run is not None:
            result = await self.chatgpt_signin.poll(run)
            if result is not None and self.chatgpt_signin.saving(run):
                saved: str | None = None
                try:
                    saved = await asyncio.to_thread(self._save_chatgpt, provider, result, actor)
                except Exception:
                    logger.warning("a ChatGPT sign-in could not be saved", exc_info=True)
                finally:
                    self.chatgpt_signin.finish(run, saved, reason="" if saved else "failed")
        return self.chatgpt_signin.state(run)

    def _save_chatgpt(self, provider: str, result: SignInResult, actor: str | None) -> str:
        spec = self.spec(provider)
        value = result.tokens.dumps()
        if result.account is None:
            label = result.label or result.tokens.label()
            if not _LABEL.fullmatch(label):
                label = spec.label
            return self._save_account(provider, value, label, None, False, actor).id
        account = result.account

        def replace(doc: RoutingDoc) -> None:
            if not any(a.id == account for a in self.accounts(provider, doc)):
                raise NotFoundError("unknown account")
            self._secrets.set(spec.secret_for(account), value, actor=actor)

        self._change(replace, actor)
        self.rest.wake(provider, account)
        self._lists.pop(provider, None)
        self._record("models.key_change", actor, provider, account=account)
        return account

    async def chatgpt_browser_start(
        self,
        provider: str,
        *,
        account: str | None = None,
        label: str = "",
        actor: str | None = None,
    ) -> ChatGPTSignInState:
        """The browser sign-in (M12 D2-39): the link to OpenAI's sign-in page."""
        self._oauth_card(provider)
        if not _LABEL.fullmatch(label):
            raise ModelsSettingError("the name is too long or has control characters")
        if account is not None and not any(
            a.id == account for a in await asyncio.to_thread(self.accounts, provider)
        ):
            raise NotFoundError("unknown account")
        started = self.chatgpt_signin.start_browser(account=account, label=label)
        self._record("models.signin_start", actor, provider, account=account or "new")
        return started

    async def chatgpt_browser_finish(
        self, provider: str, run: str, pasted: str, *, actor: str | None = None
    ) -> ChatGPTSignInState:
        """The address the browser ended on: the tokens are saved like a typed code's."""
        self._oauth_card(provider)
        result = await self.chatgpt_signin.finish_browser(run, pasted)
        if self.chatgpt_signin.saving(run):
            saved: str | None = None
            try:
                saved = await asyncio.to_thread(self._save_chatgpt, provider, result, actor)
            except Exception:
                logger.warning("a ChatGPT sign-in could not be saved", exc_info=True)
            finally:
                self.chatgpt_signin.finish(run, saved, reason="" if saved else "failed")
        return self.chatgpt_signin.state(run)

    def chatgpt_stop(self, provider: str, run: str | None = None) -> None:
        self._oauth_card(provider)
        self.chatgpt_signin.stop(run)

    def remind_tokens(self, today: date | None = None) -> list[tuple[str, str]]:
        """Remind about plan tokens that run out within :data:`TOKEN_REMIND_DAYS` days, once a
        day each. Returns the (card, account) pairs reminded about."""
        today = today or utcnow().date()
        due: list[tuple[str, str, str, date]] = []
        doc = self.doc()
        for spec in catalog.CARDS:
            if spec.kind != "plan":
                continue
            for index, account in enumerate(self.accounts(spec.id, doc), start=1):
                ends = account.expires_at
                if ends is None or ends <= today:
                    continue
                key = f"{spec.id}:{account.id}"
                if (ends - today).days > TOKEN_REMIND_DAYS or doc.reminded.get(key) == today:
                    continue
                due.append((spec.id, account.id, account.label or f"tài khoản {index}", ends))
        if not due or self.on_token_soon is None:
            return []
        sent: list[tuple[str, str]] = []
        for provider, account_id, name, ends in due:
            try:
                self.on_token_soon(provider, name, ends)
            except Exception:
                # Not marked: the next hourly look tries again the same day.
                logger.warning("a token reminder could not be sent", exc_info=True)
                continue
            sent.append((provider, account_id))

        def mark(doc: RoutingDoc) -> None:
            for card, account_id in sent:
                doc.reminded[f"{card}:{account_id}"] = today
            live = {f"{p}:{a.id}" for p, accounts in doc.accounts.items() for a in accounts}
            doc.reminded = {k: v for k, v in doc.reminded.items() if k.split("#", 1)[0] in live}

        if sent:
            self._change(mark, None)
        return sent

    async def remind_loop(self, *, every: float = REMIND_EVERY_S) -> None:
        """Check plan tokens now and then (one reminder a day at most per account)."""
        while True:
            try:
                await asyncio.to_thread(self.remind_tokens)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("checking plan tokens failed", exc_info=True)
            await asyncio.sleep(every)

    def order_accounts(
        self, provider: str, ids: Sequence[str], *, actor: str | None = None
    ) -> None:
        """Put the accounts of a card in a new order (the first is used first)."""
        self.spec(provider)

        def reorder(doc: RoutingDoc) -> None:
            accounts = self.accounts(provider, doc)
            if sorted(ids) != sorted(a.id for a in accounts) or len(set(ids)) != len(ids):
                raise ModelsSettingError("the new order must list every account once")
            by_id = {a.id: a for a in accounts}
            doc.accounts[provider] = [by_id[i] for i in ids]

        self._change(reorder, actor)
        self._record("models.account_order", actor, provider)

    # -- changing the page -------------------------------------------------------------------

    def set_order(self, order: Sequence[str], *, actor: str | None = None) -> list[str]:
        """New order of use: connected cards only, each once. MAIN is the first."""
        if len(set(order)) != len(order):
            raise ModelsSettingError("each card may appear once")

        def apply(doc: RoutingDoc) -> list[str]:
            connected = self.connected(doc)
            unknown = [p for p in order if p not in connected]
            if unknown:
                raise ModelsSettingError(f"not connected: {', '.join(unknown)}")
            doc.order = [*order, *(p for p in doc.order if p not in order)]
            return effective_order(doc.order, connected)

        result = self._change(apply, actor)
        self._record("models.order", actor, result[0] if result else "-", order=result)
        return result

    def set_card(
        self, provider: str, *, model: str | None, effort: str | None, actor: str | None = None
    ) -> Profile:
        """Model and Effort of a card (None leaves the card's default)."""
        self.spec(provider)
        if model is not None and not _MODEL_ID.fullmatch(model):
            raise ModelsSettingError("invalid model name")
        if effort is not None and effort not in EFFORT_LEVELS:
            raise ModelsSettingError("invalid Effort level")
        profile = Profile(model=model, effort=effort)

        def apply(doc: RoutingDoc) -> None:
            doc.profiles[provider] = profile

        self._change(apply, actor)
        self._record("models.card", actor, provider, model=model, effort=effort)
        return profile

    async def set_endpoint(
        self,
        provider: str,
        url: str,
        *,
        key: str | None = None,
        models: Sequence[str] = (),
        actor: str | None = None,
    ) -> list[dict[str, str]]:
        """Address (and key, for a gateway) of Ollama or a gateway card, tested first.
        ``models`` are names typed for a gateway without a model list."""
        spec = self.spec(provider)
        if not spec.endpoint:
            raise ModelsSettingError("this card has no address")
        address = await asyncio.to_thread(check_endpoint, url)
        typed = list(dict.fromkeys(m.strip() for m in models if m.strip()))
        if len(typed) > MAX_CUSTOM_MODELS or any(not _MODEL_ID.fullmatch(m) for m in typed):
            raise ModelsSettingError("invalid model names", reason="model_names")
        clean_key = _clean_key(key) if key else None
        current = await asyncio.to_thread(self.endpoint, provider)
        if clean_key is None and spec.id != "ollama" and _origin(current) != _origin(address):
            names = await asyncio.to_thread(self.names)
            if spec.secret_main in names:
                # The stored key never follows the address to another server.
                raise ModelsSettingError(
                    "enter the key again: the address now points at another server",
                    reason="key_again",
                )
        if clean_key is None and spec.id != "ollama" and not spec.key_optional:
            names = await asyncio.to_thread(self.names)
            if spec.secret_main not in names:
                raise ModelsSettingError("this card needs a key", reason="key_needed")
            clean_key = await asyncio.to_thread(self._secrets.get, spec.secret_main)
        elif clean_key is None and spec.key_optional:
            names = await asyncio.to_thread(self.names)
            if spec.secret_main in names:
                clean_key = await asyncio.to_thread(self._secrets.get, spec.secret_main)
        listed = await self.check(
            provider,
            credential=clean_key,
            endpoint=address,
            model=typed[0] if typed else None,
            actor=actor,
        )

        def apply(doc: RoutingDoc) -> None:
            doc.endpoints[provider] = address
            if typed:
                doc.custom_models[provider] = typed
            if key and clean_key:
                self._secrets.set(spec.secret_main, clean_key, actor=actor)
                if not any(a.id == catalog.MAIN_ACCOUNT for a in doc.accounts.get(provider, [])):
                    doc.accounts[provider] = [Account(id=catalog.MAIN_ACCOUNT, added_at=utcnow())]
            mine = doc.profiles.get(provider) or Profile()
            if not mine.model and (typed or listed):
                doc.profiles[provider] = mine.model_copy(
                    update={"model": typed[0] if typed else listed[0]["id"]}
                )
            if provider not in doc.order:
                doc.order.append(provider)

        await asyncio.to_thread(self._change, apply, actor)
        self.rest.wake(provider)
        self._lists.pop(provider, None)
        self._record("models.endpoint", actor, provider, key_changed=bool(key))
        # The owner fixed a local card that failed: it is back now (B2).
        if provider in (await asyncio.to_thread(self.doc)).down:
            await asyncio.to_thread(self._back, [provider])
        return listed

    def remove_endpoint(self, provider: str, *, actor: str | None = None) -> None:
        """Disconnect Ollama or a gateway: its address, key and typed models go."""
        spec = self.spec(provider)
        if not spec.endpoint:
            raise ModelsSettingError("this card has no address")

        def apply(doc: RoutingDoc) -> None:
            doc.endpoints.pop(provider, None)
            doc.custom_models.pop(provider, None)
            doc.accounts.pop(provider, None)
            doc.down.pop(provider, None)  # nothing left to wait for
            if spec.secret_main in self.names():
                self._secrets.delete(spec.secret_main, actor=actor)
            doc.order = [p for p in doc.order if p != provider]

        self._change(apply, actor)
        self._lists.pop(provider, None)
        self._record("models.disconnect", actor, provider)

    def set_background(
        self,
        *,
        auto: bool,
        provider: str | None = None,
        model: str | None = None,
        effort: str | None = "off",
        actor: str | None = None,
    ) -> Background:
        """The background model: Automatic, or a fixed card and model."""
        if not auto:
            if provider is None:
                raise ModelsSettingError("pick a card for the background model")
            self.spec(provider)
            if model is not None and not _MODEL_ID.fullmatch(model):
                raise ModelsSettingError("invalid model name")
        if effort is not None and effort not in EFFORT_LEVELS:
            raise ModelsSettingError("invalid Effort level")
        background = Background(
            auto=auto,
            provider=None if auto else provider,
            model=None if auto else model,
            effort=effort,
        )

        def apply(doc: RoutingDoc) -> None:
            doc.background = background

        self._change(apply, actor)
        self._record("models.background", actor, provider or "auto", auto=auto, model=model)
        return background

    # -- Automatic background picks ----------------------------------------------------------

    def _picks_due(self, picks: Picks | None, now: float) -> bool:
        if picks is None or not picks.sig:
            return now >= (picks.retry_at if picks else 0.0)
        return now - picks.checked >= AUTO_RECHECK_S

    async def refresh_picks(self, *, force: bool = False) -> Picks | None:
        """Ask MAIN to choose the Automatic background picks from its own list, when the
        background model is on Automatic and the last choice is a day old or the list changed.
        No usable answer means no pick: background work then runs MAIN's own model."""
        doc = await asyncio.to_thread(self.doc)
        if not doc.background.auto:
            return None
        view = await asyncio.to_thread(self.view)
        order = effective_order(doc.order, view.connected)
        if not order:
            return None
        main = order[0]
        now = self._clock()
        old = doc.picks.get(main)
        if not force and not self._picks_due(old, now):
            return old
        listing = await self.models(main, refresh=True)
        rows = [m for m in listing.models if m.get("id")]
        if not listing.live:
            failed = Picks(**(old.model_dump() if old else {}))
            failed.retry_at = now + AUTO_RETRY_S
            await asyncio.to_thread(self._save_picks, main, failed)
            return failed
        sig = signature(rows)
        if old is not None and old.sig == sig and not force:
            kept = old.model_copy(update={"checked": now})
            await asyncio.to_thread(self._save_picks, main, kept)
            return kept
        picks = Picks(sig=sig, checked=now)
        if 1 < len(rows) <= AUTO_MAX_MODELS:
            main_model = self.default_for(main, doc)
            answer = await self._ask_main(
                main, auto_prompt(self.spec(main).label, rows, main_model), view
            )
            parsed = parse_picks(answer, rows) if answer is not None else None
            if parsed is None:
                picks = Picks(retry_at=now + AUTO_RETRY_S)
            else:
                picks = Picks(**parsed, sig=sig, checked=now)
        await asyncio.to_thread(self._save_picks, main, picks)
        logger.info(
            "models background picks",
            extra={"provider": main, "light": picks.light, "mid": picks.mid},
        )
        return picks

    async def _ask_main(self, main: str, prompt: str, view: RoutingView) -> str | None:
        for step in provider_route(view.doc, main, view.accounts, effort="off"):
            try:
                built = await asyncio.to_thread(self.build, main, step.account, model=step.model)
                done = await built.complete(
                    ProviderRequest(
                        messages=[Message(Role.USER, prompt)],
                        model=step.model,
                        max_tokens=1500,
                        effort="off",
                    )
                )
                return done.text
            except ProviderError as exc:
                self.note_failure(main, step.account, exc, model=step.model)
            except EveError:
                return None
        return None

    def _save_picks(self, provider: str, picks: Picks) -> None:
        def apply(doc: RoutingDoc) -> None:
            doc.picks[provider] = picks

        self._change(apply, "eve:auto")

    # -- a local card that failed (Trung, table (a) B2) ----------------------------------------

    def mark_down(self, provider: str) -> None:
        """A chat on a local card (Ollama) failed: try the card again until it answers."""
        spec = catalog.card(provider)
        if spec is None or spec.kind != catalog.LOCAL:
            return
        self._answers.pop(provider, None)
        if provider in self.doc().down:
            return

        def apply(doc: RoutingDoc) -> None:
            doc.down.setdefault(provider, utcnow())

        self._change(apply, None)
        logger.info("local model down, watching it", extra={"provider": provider})

    def _back(self, providers: Sequence[str]) -> None:
        """These local cards answer again: forget that they failed and tell the Brains."""

        def apply(doc: RoutingDoc) -> None:
            for provider in providers:
                doc.down.pop(provider, None)

        self._change(apply, None)
        for provider in providers:
            self._answers.pop(provider, None)
            self.rest.wake(provider)
            self._record("models.local_back", None, provider)
            if self.on_local_back is not None:
                try:
                    self.on_local_back(provider)
                except Exception:  # a Brain's notice never stops the others
                    logger.warning("local model back: notice failed", exc_info=True)

    async def watch_local(self) -> list[str]:
        """Try each local card that failed once; the ones that answered
        :data:`LOCAL_BACK_AFTER` times in a row are back."""
        doc = await asyncio.to_thread(self.doc)
        back: list[str] = []
        for provider in list(doc.down):
            endpoint = self.endpoint(provider, doc)
            if not endpoint:  # disconnected meanwhile: nothing to try
                self._answers.pop(provider, None)
                continue
            accounts = doc.accounts.get(provider, [])
            credential = (
                await asyncio.to_thread(self.credential, provider, accounts[0].id)
                if accounts
                else None
            )
            try:
                await self._check(provider, credential=credential, endpoint=endpoint)
            except asyncio.CancelledError:
                raise
            except Exception:
                self._answers[provider] = 0
                continue
            self._answers[provider] = self._answers.get(provider, 0) + 1
            if self._answers[provider] >= LOCAL_BACK_AFTER:
                back.append(provider)
        if back:
            await asyncio.to_thread(self._back, back)
        return back

    async def local_loop(self, *, every: float = LOCAL_WATCH_S) -> None:
        """Watch local cards that failed (cheap when none did)."""
        while True:
            await asyncio.sleep(every)
            try:
                await self.watch_local()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("watching local models failed", exc_info=True)

    async def auto_loop(self, *, first_delay: float = AUTO_FIRST_DELAY_S) -> None:
        """Keep the Automatic picks fresh (cheap when nothing is due)."""
        await asyncio.sleep(first_delay)
        while True:
            try:
                await self.refresh_picks()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("models background picks failed", exc_info=True)
            await asyncio.sleep(AUTO_INTERVAL_S)
