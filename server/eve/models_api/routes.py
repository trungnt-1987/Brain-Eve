# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/models/...``: the Models page (EVE-100). Shared by every Brain.

* ``GET /api/models/page``: cards, accounts (never a value: the last four characters at most),
  order of use, background model and its Automatic picks.
* ``GET /api/models/{card}/models``: the card's models, live (kept five minutes) or built in.
* ``POST /api/models/{card}/accounts`` ``{value, label?, expires_at?, ack?}``: add a key or
  plan token. It is tested first and not saved when the test fails.
* ``PUT /api/models/{card}/accounts/{id}/key``, ``PATCH`` and ``DELETE`` of
  ``/api/models/{card}/accounts/{id}``, ``PUT /api/models/{card}/accounts/order``: change,
  switch off, rename, remove, reorder.
* ``POST /api/models/{card}/test``: test the saved key again ("Kiểm tra lại").
* ``PUT /api/models/order``, ``PUT /api/models/{card}/card``, ``PUT /api/models/background``.
* ``POST /api/models/{card}/wake`` and ``/disconnect``: a card's ⋯ menu.
* ``POST /api/models/{card}/signin`` ``{account?, label?}``, ``POST .../signin/code`` ``{code}``,
  ``GET`` and ``DELETE .../signin``: "Kết nối Claude" (part (c)): Eve runs ``claude setup-token``,
  the page shows its claude.ai link and sends back the code; the token is saved, never shown.
* ``POST /api/models/{card}/login`` ``{account?, label?}``, ``POST .../login/code`` ``{code, run}``,
  ``GET`` and ``DELETE .../login``: "Kết nối Claude" step 1 (M12 D2-17): the full claude.ai
  sign-in (``claude auth login --claudeai``); the session stays in the account's folder.
* ``PUT``/``DELETE /api/models/{card}/endpoint``: address of Ollama or a gateway.
* ``GET /api/models/ollama/recommendation`` and ``/ollama/models``.

The owner's session is enough (round 14 B2: no TOTP, as in ma_nguon-mau). Every change is in
the audit log. Tests and reading a list again are not rate limited, as in ma_nguon-mau (table (a)
A2). Request bodies refuse unknown fields.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from eve.auth.routes import SessionDep, StateDep
from eve.core.errors import EveError, NotFoundError
from eve.providers import catalog
from eve.providers.base import ProviderUnavailableError
from eve.providers.chatgpt_auth import ChatGPTSignInState
from eve.providers.ollama import recommend_hardware, suggested_url
from eve.providers.routing import effective_order
from eve.providers.service import AccountView, ModelsService, ModelsSettingError

router = APIRouter(tags=["models"])

CardId = Annotated[str, Path(pattern=r"^[a-z][a-z0-9_]{1,31}$")]
AccountId = Annotated[str, Path(pattern=r"^(main|[a-z0-9]{8})$")]
ModelName = Annotated[str, Field(min_length=1, max_length=128)]
Effort = Annotated[str | None, Field(default=None, max_length=8)]


class AccountOut(BaseModel):
    """One account of a card. Never the value."""

    id: str
    label: str
    enabled: bool
    has_key: bool
    hint: str | None
    expires_at: date | None
    resting_until: datetime | None
    resting_kind: str | None
    #: Claude Code: signed in to claude.ai with a full session (its email and plan), and
    #: whether Claude refused that session (runs then use the backup token).
    session: bool = False
    email: str = ""
    plan: str = ""
    session_lost: bool = False

    @classmethod
    def of(cls, view: AccountView) -> AccountOut:
        until = (
            datetime.fromtimestamp(view.resting_until).astimezone() if view.resting_until else None
        )
        return cls(**{**view.__dict__, "resting_until": until})


class CardOut(BaseModel):
    """One card of the Models page."""

    id: str
    label: str
    kind: str
    connected: bool
    #: Place in the order of use (0 = MAIN), None when not connected.
    position: int | None
    multi: bool
    needs_endpoint: bool
    key_optional: bool
    supports_tools: bool
    effort_supported: bool
    live_list: bool
    #: Signs in with the account in a browser (ChatGPT): no key to paste.
    oauth: bool = False
    notice: str | None
    notice_acked: bool
    model: str | None
    default_model: str
    effort: str | None
    endpoint: str | None
    custom_models: list[str]
    accounts: list[AccountOut]


class PicksOut(BaseModel):
    light: str
    mid: str
    ladder: list[str]
    checked_at: datetime | None


class BackgroundOut(BaseModel):
    auto: bool
    provider: str | None
    model: str | None
    effort: str | None
    #: What background work runs first right now (card and model).
    running_provider: str | None
    running_model: str | None
    picks: PicksOut | None


class PageOut(BaseModel):
    order: list[str]
    main: str | None
    cards: list[CardOut]
    background: BackgroundOut
    #: Put in the Ollama address box while none is saved: the Docker host, else localhost.
    ollama_suggested: str | None = None


class ModelRow(BaseModel):
    id: str
    description: str = ""


class ModelListOut(BaseModel):
    models: list[ModelRow]
    live: bool
    error: str | None


class _In(BaseModel):
    """A request body: unknown fields are refused."""

    model_config = ConfigDict(extra="forbid")


class AccountIn(_In):
    value: str = Field(min_length=1, max_length=4096)
    label: str = Field(default="", max_length=40)
    expires_at: date | None = None
    #: The owner ticked "Tôi đã hiểu" under the card's notice (DeepSeek).
    ack: bool = False


class KeyIn(_In):
    value: str = Field(min_length=1, max_length=4096)
    expires_at: date | None = None
    #: As for AccountIn: a card added with ``eve secret set`` has no acknowledgement yet.
    ack: bool = False


class SignInIn(_In):
    #: The account whose token the sign-in replaces ("Lấy token mới"); none adds an account.
    account: str | None = Field(default=None, pattern=r"^(main|[a-z0-9]{8})$")
    label: str = Field(default="", max_length=40)


#: The id of one sign-in, as its start gave it: a box only acts on the sign-in it started.
_RUN = r"^[A-Za-z0-9_-]{8,64}$"


class CodeIn(_In):
    code: str = Field(min_length=1, max_length=2048)
    run: str = Field(pattern=_RUN)


class CallbackIn(_In):
    #: The address the browser went to after the ChatGPT sign-in (or the bare code in it).
    url: str = Field(min_length=1, max_length=4096)
    run: str = Field(pattern=_RUN)


class SignInOut(BaseModel):
    #: ``idle``, ``waiting`` (the link is open) or ``ended``.
    state: str
    link: str = ""
    account: str | None = None
    #: Whether this server can run ``claude setup-token`` (else the owner pastes a token).
    available: bool = True
    #: The sign-in's id, to send back with the code, the look and the cancel.
    run: str = ""
    #: ChatGPT only: the code to type at ``link`` (auth.openai.com/codex/device).
    user_code: str = ""
    #: ChatGPT only, once ``state`` is ``done``: why a sign-in ended without an account.
    reason: str = ""
    #: ChatGPT only: ``device`` (type ``user_code`` at ``link``) or ``browser`` (sign in at
    #: ``link``, paste back the address the browser ends on).
    way: str = ""


class AccountPatch(_In):
    enabled: bool | None = None
    label: str | None = Field(default=None, max_length=40)


class IdsIn(_In):
    ids: list[Annotated[str, Field(max_length=32)]] = Field(max_length=200)


class CardIn(_In):
    model: ModelName | None = None
    effort: Effort = None


class EndpointIn(_In):
    url: str = Field(min_length=8, max_length=300)
    key: str | None = Field(default=None, max_length=4096)
    models: list[ModelName] = Field(default_factory=list, max_length=20)


class BackgroundIn(_In):
    auto: bool
    provider: str | None = Field(default=None, max_length=32)
    model: ModelName | None = None
    effort: Effort = "off"


class TestOut(BaseModel):
    ok: bool
    models: int


def _models(state: StateDep) -> ModelsService:
    return state.core.models


def _page(state: StateDep) -> PageOut:
    service = _models(state)
    doc = service.doc()
    names = service.names()
    connected = service.connected(doc, names)
    order = effective_order(doc.order, connected)
    cards: list[CardOut] = []
    for spec in catalog.CARDS:
        mine = doc.profiles.get(spec.id)
        cards.append(
            CardOut(
                id=spec.id,
                label=spec.label,
                kind=spec.kind,
                connected=spec.id in connected,
                position=order.index(spec.id) if spec.id in order else None,
                multi=spec.multi,
                needs_endpoint=spec.endpoint,
                key_optional=spec.key_optional,
                supports_tools=spec.supports_tools,
                effort_supported=spec.effort,
                live_list=spec.live_list,
                oauth=spec.oauth,
                notice=spec.notice,
                notice_acked=spec.id in doc.acks,
                model=mine.model if mine else None,
                default_model=catalog.default_model(state.settings, spec.id),
                effort=mine.effort if mine else None,
                endpoint=service.endpoint(spec.id, doc) if spec.endpoint else None,
                custom_models=list(doc.custom_models.get(spec.id, [])),
                accounts=[AccountOut.of(a) for a in service.account_views(spec.id, doc, names)],
            )
        )
    steps = state.chat.registry.background()
    main = order[0] if order else None
    picks = doc.picks.get(main) if main else None
    bg = doc.background
    return PageOut(
        order=order,
        main=main,
        cards=cards,
        ollama_suggested=None if service.endpoint("ollama", doc) else suggested_url(),
        background=BackgroundOut(
            auto=bg.auto,
            provider=bg.provider,
            model=bg.model,
            effort=bg.effort,
            running_provider=steps[0].provider if steps else None,
            running_model=steps[0].model if steps else None,
            picks=(
                PicksOut(
                    light=picks.light,
                    mid=picks.mid,
                    ladder=picks.ladder,
                    checked_at=datetime.fromtimestamp(picks.checked).astimezone()
                    if picks.checked
                    else None,
                )
                if picks is not None and picks.sig
                else None
            ),
        ),
    )


@router.get("/api/models/page")
def models_page(state: StateDep, _: SessionDep) -> PageOut:
    """Everything the Models page shows."""
    return _page(state)


@router.get("/api/models/ollama/recommendation")
def ollama_recommendation(
    _: SessionDep,
    gpu_vram_gb: Annotated[float | None, Query(ge=0, le=512)] = None,
    unified_memory: bool = False,
) -> dict[str, object]:
    """Which local models fit. Without a GPU size, assumes this machine is CPU-only."""
    rec = recommend_hardware(gpu_vram_gb=gpu_vram_gb, unified_memory=unified_memory)
    return {
        "cpu_count": rec.cpu_count,
        "ram_gb": rec.ram_gb,
        "gpu_vram_gb": rec.gpu_vram_gb,
        "tier": rec.tier.tier,
        "models": list(rec.tier.models),
        "suitable_for": rec.tier.suitable_for,
        "note": rec.tier.note,
        "warnings": list(rec.warnings),
    }


@router.get("/api/models/ollama/models")
async def ollama_models(state: StateDep, _: SessionDep) -> list[str]:
    """Models pulled on the Ollama host (names only)."""
    service = _models(state)
    if not await asyncio.to_thread(service.usable, "ollama"):
        raise ProviderUnavailableError("Ollama has no address yet")
    listing = await service.models("ollama", refresh=True)
    if listing.error:
        raise EveError("could not read the models of the Ollama host", kind=listing.error)
    return [m["id"] for m in listing.models]


@router.get("/api/models/{card}/models")
async def card_models(
    card: CardId, state: StateDep, _: SessionDep, refresh: bool = False
) -> ModelListOut:
    """The card's models: live from the provider, or the built-in list. ``refresh`` reads
    them from the provider again instead of the 5-minute copy."""
    listing = await _models(state).models(card, refresh=refresh)
    return ModelListOut(
        models=[ModelRow(**m) for m in listing.models], live=listing.live, error=listing.error
    )


@router.post("/api/models/{card}/accounts", status_code=201)
async def add_account(
    card: CardId, body: AccountIn, state: StateDep, info: SessionDep
) -> AccountOut:
    """Add a key or plan token; tested first, never saved when the test fails."""
    view = await _models(state).connect(
        card,
        body.value,
        label=body.label,
        expires_at=body.expires_at,
        ack=body.ack,
        actor=info.username,
    )
    # A new key may not have the built-in default model (QA2-003): the card then gets one
    # the account really has, before the first chat finds out.
    await _models(state).settle_default(card, view.id)
    return AccountOut.of(view)


@router.put("/api/models/{card}/accounts/order")
def order_accounts(card: CardId, body: IdsIn, state: StateDep, info: SessionDep) -> PageOut:
    _models(state).order_accounts(card, body.ids, actor=info.username)
    return _page(state)


@router.put("/api/models/{card}/accounts/{account}/key")
async def change_key(
    card: CardId,
    account: AccountId,
    body: KeyIn,
    state: StateDep,
    info: SessionDep,
) -> AccountOut:
    """Replace one account's key or token, tested first."""
    view = await _models(state).change_key(
        card,
        account,
        body.value,
        expires_at=body.expires_at,
        ack=body.ack,
        actor=info.username,
    )
    return AccountOut.of(view)


@router.patch("/api/models/{card}/accounts/{account}")
def update_account(
    card: CardId, account: AccountId, body: AccountPatch, state: StateDep, info: SessionDep
) -> AccountOut:
    view = _models(state).update_account(
        card, account, enabled=body.enabled, label=body.label, actor=info.username
    )
    return AccountOut.of(view)


@router.delete("/api/models/{card}/accounts/{account}", status_code=204)
def remove_account(card: CardId, account: AccountId, state: StateDep, info: SessionDep) -> None:
    _models(state).remove_account(card, account, actor=info.username)


@router.post("/api/models/{card}/disconnect", status_code=204)
def disconnect_card(card: CardId, state: StateDep, info: SessionDep) -> None:
    """Disconnect the whole card: its keys or tokens (and address) go."""
    _models(state).disconnect(card, actor=info.username)


@router.post("/api/models/{card}/wake")
def wake_card(card: CardId, state: StateDep, info: SessionDep) -> PageOut:
    """ "Dùng lại ngay": the card's keys are no longer resting."""
    _models(state).wake(card, actor=info.username)
    return _page(state)


@router.post("/api/models/{card}/signin")
async def signin_start(
    card: CardId, body: SignInIn, state: StateDep, info: SessionDep
) -> SignInOut:
    """Start "Kết nối Claude" (the claude.ai sign-in link of ``claude setup-token``) or, on the
    ChatGPT card, "Đăng nhập ChatGPT" (a code to type at auth.openai.com)."""
    if _oauth(card):
        now = await _models(state).chatgpt_start(
            card, account=body.account, label=body.label, actor=info.username
        )
        return _chatgpt_out(now)
    run, link = await _models(state).signin_start(
        card, account=body.account, label=body.label, actor=info.username
    )
    return SignInOut(state="waiting", link=link, account=body.account, run=run)


@router.post("/api/models/{card}/signin/browser")
async def signin_browser(
    card: CardId, body: SignInIn, state: StateDep, info: SessionDep
) -> SignInOut:
    """ChatGPT only: the link to OpenAI's sign-in page (M12 D2-39, as in ma_nguon-mau)."""
    if not _oauth(card):
        raise NotFoundError("this card has no browser sign-in")
    now = await _models(state).chatgpt_browser_start(
        card, account=body.account, label=body.label, actor=info.username
    )
    return _chatgpt_out(now)


@router.post("/api/models/{card}/signin/callback")
async def signin_callback(
    card: CardId, body: CallbackIn, state: StateDep, info: SessionDep
) -> SignInOut:
    """ChatGPT only: the address the browser went to after signing in. The account is saved
    and ``state`` is ``done``; a paste that is not that address is refused (422, reason
    ``paste``) and the sign-in keeps waiting."""
    if not _oauth(card):
        raise NotFoundError("this card has no browser sign-in")
    now = await _models(state).chatgpt_browser_finish(card, body.run, body.url, actor=info.username)
    return _chatgpt_out(now)


@router.post("/api/models/{card}/signin/code", status_code=201)
async def signin_code(card: CardId, body: CodeIn, state: StateDep, info: SessionDep) -> AccountOut:
    """The code claude.ai showed: the token it gives is tested and saved for one year."""
    view = await _models(state).signin_code(card, body.code, body.run, actor=info.username)
    return AccountOut.of(view)


@router.get("/api/models/{card}/signin")
async def signin_state(
    card: CardId,
    state: StateDep,
    info: SessionDep,
    run: Annotated[str | None, Query(pattern=_RUN)] = None,
) -> SignInOut:
    """Whether a sign-in (``run``: that one) is waiting for its code; it ends by itself after
    15 minutes. On the ChatGPT card this also asks OpenAI whether the code was typed, and saves
    the account once it was (``state`` is then ``done``)."""
    service = _models(state)
    if _oauth(card):
        signed = await service.chatgpt_state(card, run, actor=info.username)
        return _chatgpt_out(signed, run=run is not None)
    now = service.signin_state(card, run)
    return SignInOut(
        state=now.state,
        link=now.link,
        account=now.account,
        available=service.signin.available(),
        run=now.run if run else "",
    )


@router.delete("/api/models/{card}/signin", status_code=204)
def signin_stop(
    card: CardId,
    state: StateDep,
    _: SessionDep,
    run: Annotated[str | None, Query(pattern=_RUN)] = None,
) -> None:
    """Cancel the sign-in (``run``: only that one); the command stops and its output is
    forgotten."""
    if _oauth(card):
        _models(state).chatgpt_stop(card, run)
        return
    _models(state).signin_stop(card, run)


@router.post("/api/models/{card}/login")
async def login_start(card: CardId, body: SignInIn, state: StateDep, info: SessionDep) -> SignInOut:
    """Start "Kết nối Claude" step 1: the claude.ai link of ``claude auth login --claudeai``.
    With ``account`` the new session replaces that account's ("Đổi tài khoản claude.ai")."""
    run, link = await _models(state).login_start(
        card, account=body.account, label=body.label, actor=info.username
    )
    return SignInOut(state="waiting", link=link, account=body.account, run=run)


@router.post("/api/models/{card}/login/code", status_code=201)
async def login_code(card: CardId, body: CodeIn, state: StateDep, info: SessionDep) -> AccountOut:
    """The code claude.ai showed: the session is saved and tested; the account comes back."""
    view = await _models(state).login_code(card, body.code, body.run, actor=info.username)
    return AccountOut.of(view)


@router.get("/api/models/{card}/login")
def login_state(
    card: CardId,
    state: StateDep,
    _: SessionDep,
    run: Annotated[str | None, Query(pattern=_RUN)] = None,
) -> SignInOut:
    """Whether the claude.ai sign-in (``run``: that one) is waiting for its code."""
    service = _models(state)
    now = service.login_state(card, run)
    return SignInOut(
        state=now.state,
        link=now.link,
        account=now.account,
        available=service.login.available(),
        run=now.run if run else "",
    )


@router.delete("/api/models/{card}/login", status_code=204)
def login_stop(
    card: CardId,
    state: StateDep,
    _: SessionDep,
    run: Annotated[str | None, Query(pattern=_RUN)] = None,
) -> None:
    """Cancel the claude.ai sign-in (``run``: only that one); its folder is removed."""
    _models(state).login_stop(card, run)


def _oauth(card: str) -> bool:
    spec = catalog.card(card)
    return bool(spec and spec.oauth)


def _chatgpt_out(now: ChatGPTSignInState, *, run: bool = True) -> SignInOut:
    return SignInOut(
        state=now.state,
        link=now.link,
        account=now.account,
        run=now.run if run else "",
        user_code=now.user_code,
        reason=now.reason,
        way=now.way,
    )


@router.post("/api/models/{card}/test")
async def retest_card(card: CardId, state: StateDep, info: SessionDep) -> TestOut:
    """Test the card as saved, on its first usable account ("Kiểm tra lại")."""
    service = _models(state)
    accounts = await asyncio.to_thread(service.usable, card)
    if not accounts:
        raise ModelsSettingError("this card is not connected")
    account = accounts[0][0]
    credential = await asyncio.to_thread(service.credential, card, account)
    listed = await service.check(
        card,
        credential=credential,
        endpoint=service.endpoint(card),
        actor=info.username,
        account=account,
        session_dir=await asyncio.to_thread(service.session_dir, card, account),
    )
    service.rest.wake(card, account)
    await service.settle_default(card, account)
    return TestOut(ok=True, models=len(listed))


@router.put("/api/models/order")
def set_order(body: IdsIn, state: StateDep, info: SessionDep) -> PageOut:
    """New order of use; the first card becomes MAIN."""
    _models(state).set_order(body.ids, actor=info.username)
    return _page(state)


@router.put("/api/models/background")
def set_background(body: BackgroundIn, state: StateDep, info: SessionDep) -> PageOut:
    _models(state).set_background(
        auto=body.auto,
        provider=body.provider,
        model=body.model,
        effort=body.effort,
        actor=info.username,
    )
    return _page(state)


@router.put("/api/models/{card}/card")
def set_card(card: CardId, body: CardIn, state: StateDep, info: SessionDep) -> PageOut:
    """Model and Effort picked on a card."""
    _models(state).set_card(card, model=body.model, effort=body.effort, actor=info.username)
    return _page(state)


@router.put("/api/models/{card}/endpoint")
async def set_endpoint(
    card: CardId, body: EndpointIn, state: StateDep, info: SessionDep
) -> ModelListOut:
    """Address (and key) of Ollama or a gateway, tested first."""
    listed = await _models(state).set_endpoint(
        card, body.url, key=body.key, models=body.models, actor=info.username
    )
    return ModelListOut(models=[ModelRow(**m) for m in listed], live=bool(listed), error=None)


@router.delete("/api/models/{card}/endpoint", status_code=204)
def remove_endpoint(card: CardId, state: StateDep, info: SessionDep) -> None:
    _models(state).remove_endpoint(card, actor=info.username)
