# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Provider registry of one Brain: which cards exist, the steps to try, building a provider.

The Models page itself (order of use, accounts, background model) is the core
:class:`~eve.providers.service.ModelsService`, shared by every Brain; the registry adds the
Brain's own Claude Code sandbox and the providers set up in code (tests, plugins).
"""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from eve.core.config import Settings
from eve.core.errors import EveError, NotFoundError
from eve.providers import catalog
from eve.providers.base import (
    CancelToken,
    Completion,
    Provider,
    ProviderError,
    ProviderInfo,
    ProviderRequest,
    ProviderUnavailableError,
)
from eve.providers.build import context_window
from eve.providers.failover import CHAT_SWITCH_KINDS, SWITCH_KINDS
from eve.providers.routing import (
    AccountsOf,
    RoutingDoc,
    Step,
    Tier,
    background_route,
    chat_route,
    effective_order,
    provider_route,
)
from eve.providers.service import ModelsService
from eve.security.secrets import SecretStore
from eve.usage.ledger import UsageLedger

#: Names kept for code and tests from before EVE-100.
ANTHROPIC_KEY = catalog.BY_ID["anthropic"].secret_main
CLAUDE_CODE_TOKEN = catalog.BY_ID["claude_code"].secret_main
OPENAI_KEY = catalog.BY_ID["openai"].secret_main
OPENROUTER_KEY = catalog.BY_ID["openrouter"].secret_main
GEMINI_KEY = catalog.BY_ID["gemini"].secret_main
PROVIDER_SECRETS = tuple(c.secret_main for c in catalog.CARDS if c.id != "ollama")
SPECS = catalog.BY_ID

_NOTES = {
    "ollama": "set its address on the Models page (or EVE_OLLAMA_BASE_URL)",
    "openai_compat": "set its address on the Models page",
    "anthropic_compat": "set its address on the Models page",
}


def _card_effort(doc: RoutingDoc, provider_id: str) -> str | None:
    """The Effort set on a card on the Models page, or None."""
    mine = doc.profiles.get(provider_id)
    return mine.effort if mine is not None else None


logger = logging.getLogger("eve.providers")


class ProviderRegistry:
    """Look up cards, route a request over them and build providers."""

    def __init__(
        self,
        settings: Settings,
        secrets: SecretStore,
        *,
        workspace: Path | None = None,
        models: ModelsService | None = None,
    ) -> None:
        self._settings = settings
        #: Working folder of the Claude Code provider; one per Brain (ADR 0012).
        self.workspace = workspace or settings.data_dir / "provider-workspace"
        self.models = models or ModelsService(settings, secrets)
        self._overrides: dict[str, Callable[[], Provider]] = {}
        #: Counts the tokens of calls made for a chatbot or a background job (v0.1.0, B7).
        self.ledger: UsageLedger | None = None
        self._source: str | None = None

    def metered(self, source: str) -> ProviderRegistry:
        """The same cards and accounts, counting what :meth:`complete` uses under ``source``
        (``chatbot``, ``background`` or ``workflow``). Chats count their own tokens in the
        message."""
        view = copy.copy(self)
        view._source = source
        return view

    # -- what exists -------------------------------------------------------------------------

    def available(self) -> list[ProviderInfo]:
        """Every card in catalog order, with ``configured`` = connected. Never reveals keys."""
        doc = self.models.doc()
        connected = set(self.models.connected(doc))
        out: list[ProviderInfo] = []
        for spec in catalog.CARDS:
            if spec.id in self._overrides:
                out.append(self._overrides[spec.id]().info())
                continue
            out.append(
                ProviderInfo(
                    id=spec.id,
                    label=spec.label,
                    default_model=self.default_model(spec.id, doc),
                    context_window=context_window(self._settings, spec.id),
                    supports_tools=spec.supports_tools,
                    offline=spec.kind == catalog.LOCAL,
                    configured=spec.id in connected,
                    note=None
                    if spec.id in connected
                    else _NOTES.get(spec.id, "connect it on the Models page"),
                    models=self.models_of(spec.id, doc),
                    effort=spec.effort,
                    kind=spec.kind,
                    card_effort=_card_effort(doc, spec.id),
                    down=spec.id in doc.down,
                )
            )
        out.extend(f().info() for k, f in self._overrides.items() if k not in catalog.BY_ID)
        return out

    def known(self, provider_id: str) -> bool:
        """Whether a provider id exists (a card or a provider set up in code)."""
        return provider_id in catalog.BY_ID or provider_id in self._overrides

    def connected(self) -> list[str]:
        """Cards that can answer now; providers set up in code count as connected."""
        live = self.models.connected()
        return [*live, *(k for k in self._overrides if k not in live)]

    def order(self) -> list[str]:
        """The order of use: MAIN first, then the fallbacks."""
        return effective_order(self.models.doc().order, self.connected())

    def main(self) -> str | None:
        """The MAIN card, or None when nothing is connected."""
        order = self.order()
        return order[0] if order else None

    def override(self, provider_id: str, factory: Callable[[], Provider]) -> None:
        """Register a custom provider factory (tests now, plugins in M6)."""
        self._overrides[provider_id] = factory

    def default_model(self, provider_id: str, doc: RoutingDoc | None = None) -> str:
        """The model a card runs when nothing is picked on it."""
        doc = doc if doc is not None else self.models.doc()
        return self.models.default_for(provider_id, doc)

    def models_of(self, provider_id: str, doc: RoutingDoc | None = None) -> tuple[str, ...]:
        """Model list of a card for the chat picker: built-in, fastest first (the live list is
        on the Models API); a signed-in plan (ChatGPT) shows its account's live list once read,
        since a Free account may not use the built-in names (M12)."""
        spec = catalog.card(provider_id)
        live = self.models.live_models(provider_id) if spec is not None and spec.oauth else None
        listed = list(live or catalog.builtin_models(self._settings, provider_id))
        model = self.default_model(provider_id, doc)
        if model and model not in listed:
            listed.append(model)
        return tuple(listed)

    # Kept for callers from before EVE-100.
    models_for = models_of

    # -- routing -----------------------------------------------------------------------------

    def _view(self) -> tuple[RoutingDoc, list[str], AccountsOf]:
        view = self.models.view()
        connected = [*view.connected, *(k for k in self._overrides if k not in view.connected)]

        def accounts(provider: str, model: str | None = None) -> list[tuple[str | None, float]]:
            if provider in self._overrides:
                rest = self.models.rest.resting(provider, "-", model or "")
                return [(None, rest.until if rest else 0.0)]
            return view.accounts(provider, model)

        return view.doc, connected, accounts

    def _pinned(self, pin: str | None, connected: list[str]) -> tuple[str | None, bool]:
        """``(pin to route on, stay)`` for a chat or job pinned to ``pin``.

        A pin on a card that is not connected falls back to the order of use, and the chat
        shows a line saying so (round 14 D1, as ma_nguon-mau does for an agent whose key was
        removed). A local card (Ollama) is the exception: its chats and jobs never go to a
        cloud provider, so it fails instead, and while connected it stays on its own card."""
        if not pin:
            return None, False
        spec = catalog.card(pin)
        if spec is None and pin not in self._overrides:
            raise NotFoundError(f"unknown provider {pin!r}")
        local = spec is not None and spec.kind == catalog.LOCAL
        if pin not in connected:
            if local:
                raise ProviderUnavailableError(
                    f"{spec.label if spec else pin} is not connected",
                    hint="a local model never hands a chat to a cloud provider: connect it "
                    "again on the Models page or pick another model for this chat",
                )
            return None, False
        return pin, local

    def route(
        self, *, pin: str | None = None, model: str | None = None, effort: str | None = None
    ) -> list[Step]:
        """Steps for a chat answer (the chat's pick, then the order of use)."""
        doc, connected, accounts = self._view()
        used, stay = self._pinned(pin, connected)
        return chat_route(
            doc,
            connected,
            accounts,
            pin=used,
            pin_model=model if used else None,
            effort=effort,
            stay=stay,
        )

    def background(
        self, tier: Tier = "mid", *, pin: str | None = None, model: str | None = None
    ) -> list[Step]:
        """Steps for background work: a job's own pick or the background model, then MAIN and
        the fallbacks."""
        doc, connected, accounts = self._view()
        used, stay = self._pinned(pin, connected)
        first = (used, model, None) if used else None
        return background_route(
            doc,
            connected,
            accounts,
            tier=tier,
            first=first,
            plan_cards=catalog.PLAN_CARDS,
            stay=stay,
        )

    def single(
        self, provider_id: str, *, model: str | None = None, effort: str | None = None
    ) -> list[Step]:
        """Steps that stay on one card (its accounts in turn)."""
        doc, connected, accounts = self._view()
        if provider_id not in connected:
            return []
        return provider_route(doc, provider_id, accounts, model=model, effort=effort)

    def stand_in_note(self, pin: str | None, step: Step | None, model: str | None = None) -> str:
        """One line for the owner when another card than the pinned one (an assistant's own
        Model) gave the answer, "" otherwise (v0.1.28, QA5-001: the order of use still takes
        over while the pinned card rests or is not connected, but never silently)."""
        if not pin or step is None or step.provider == pin:
            return ""
        wanted = catalog.card(pin)
        used = catalog.card(step.provider)
        why = "đang tạm nghỉ" if pin in self.connected() else "chưa kết nối"
        name = f"{used.label if used else step.provider}"
        ran = model or step.model or self.default_model(step.provider)
        if ran:
            name += f" · {ran}"
        return (
            f"Lưu ý: Model riêng của trợ lý ({wanted.label if wanted else pin}) {why}, "
            f"lượt này do {name} trả lời thay."
        )

    def build(self, step: Step) -> Provider:
        """The provider for one step."""
        if step.provider in self._overrides:
            return self._overrides[step.provider]()
        return self.models.build(step.provider, step.account, workspace=self.workspace)

    def failed(self, step: Step, error: EveError, *, chat: bool = False) -> bool:
        """Note a failed step; whether the next step may do better. A chat moves on only
        after a limit or a refused sign-in (ma_nguon-mau); background work also after an
        outage or a missing model."""
        if not isinstance(error, ProviderError):
            return isinstance(error, ProviderUnavailableError)
        self.models.note_failure(
            step.provider,
            step.account if step.provider not in self._overrides else None,
            error,
            model=step.model,
        )
        return error.kind in (CHAT_SWITCH_KINDS if chat else SWITCH_KINDS)

    async def complete(
        self, request: ProviderRequest, steps: Sequence[Step], cancel: CancelToken | None = None
    ) -> tuple[Completion, Step]:
        """Run ``request`` on the first step that answers, on each step's model. Nothing
        reaches anyone before the whole answer is in, so moving on is always safe."""
        if not steps:
            raise ProviderUnavailableError("no model is connected yet")
        last: EveError | None = None
        for step in steps:
            try:
                provider = self.build(step)
                effort = request.effort if request.effort is not None else step.effort
                attempt = replace(
                    request,
                    model=step.model,
                    # Tools only for a card that can call them (v0.0.3 B4).
                    tools=request.tools if provider.supports_tools else (),
                    effort=effort,
                )
                done = await provider.complete(attempt, cancel)
                wanted = next((s for s in steps if s.role == "pin"), None)
                if wanted is not None and wanted.provider != step.provider:
                    # Recorded every time; what the owner sees is stand_in_note().
                    logger.info(
                        "pinned model replaced",
                        extra={
                            "pinned": wanted.provider,
                            "provider": step.provider,
                            "model": done.model or step.model,
                        },
                    )
                if self.ledger is not None and self._source is not None:
                    self.ledger.record(
                        self._source,
                        step.provider,
                        done.model or step.model,
                        done.usage.input_tokens,
                        done.usage.output_tokens,
                        done.usage.estimated,
                    )
                return done, step
            except EveError as exc:
                last = exc
                if not self.failed(step, exc):
                    raise
        raise last or ProviderUnavailableError("no model is connected yet")

    # -- before EVE-100 ----------------------------------------------------------------------

    def get(self, provider_id: str | None = None) -> Provider:
        """Build one card (MAIN when None) on its first usable account, or raise if unknown
        or not connected. Routing callers use :meth:`route` and :meth:`build` instead."""
        provider_id = provider_id or self.main() or self._settings.models_default
        if provider_id in self._overrides:
            return self._overrides[provider_id]()
        spec = catalog.card(provider_id)
        if spec is None:
            raise NotFoundError(f"unknown provider {provider_id!r}")
        steps = self.single(provider_id)
        if not steps:
            raise ProviderUnavailableError(
                f"{spec.label} is not connected",
                hint=_NOTES.get(provider_id, "connect it on the Models page"),
            )
        return self.build(steps[0])
