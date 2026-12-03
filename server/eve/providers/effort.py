# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Thinking level (the Effort slider under the chat box, M9 PR4) for Claude models.

Eve's six levels follow ma_nguon-mau's slider. Claude takes ``output_config.effort`` with
``low``, ``medium``, ``high``, ``xhigh`` and ``max``. Current Claude models cannot switch
thinking off (Opus 5.5 rejects ``thinking: disabled``), so "off" asks for the lightest level.
Models older than Opus 4.6 / Sonnet 4.6 either reject the field or take fewer levels; for those
nothing is sent and the model keeps its own default.
"""

from __future__ import annotations

import re

from eve.providers.base import EFFORT_LEVELS

_CLAUDE = {
    "off": "low",
    "low": "low",
    "medium": "medium",
    "high": "high",
    "xhigh": "xhigh",
    "ultra": "max",
}
#: Models that take every level, ``xhigh`` included.
_ALL_LEVELS = re.compile(r"^(claude-)?((fable|mythos|opus|sonnet|haiku)-5|opus-4-[78])(\b|[-.])")
#: Models that take ``low``..``max`` but not ``xhigh``.
_NO_XHIGH = re.compile(r"^(claude-)?(opus|sonnet)-4-6(\b|[-.])")


def claude_effort(model: str | None, level: str | None) -> str | None:
    """The ``effort`` value for ``model`` at Eve's ``level``, or None to send nothing."""
    if not level or level not in EFFORT_LEVELS or not model:
        return None
    name = model.strip().lower()
    if _ALL_LEVELS.match(name):
        return _CLAUDE[level]
    if _NO_XHIGH.match(name):
        value = _CLAUDE[level]
        return "high" if value == "xhigh" else value
    return None


# -- other providers (EVE-100) -----------------------------------------------------------------
#
# "off" means: send no thinking setting at all, except where the model thinks unless told not
# to (DeepSeek, Ollama's thinking models); there "off" is said out loud.

#: Eve level to the ``low|medium|high`` that OpenAI-style APIs take.
_API = {"low": "low", "medium": "medium", "high": "high", "xhigh": "high", "ultra": "high"}
_DEEPSEEK = {"low": "low", "medium": "high", "high": "high", "xhigh": "max", "ultra": "max"}
#: Eve level to a Gemini 2.5 thinking budget in tokens.
_GEMINI_BUDGET = {"low": 1024, "medium": 4096, "high": 12288, "xhigh": 24576, "ultra": 32768}
_GEMINI_VERSION = re.compile(r"(?:^|/)gemini-(\d+)(?:\.(\d+))?")


def _on(level: str | None) -> bool:
    return bool(level) and level in EFFORT_LEVELS and level != "off"


def openai_reasoning(model: str | None) -> bool:
    """OpenAI models that take ``reasoning_effort`` (o-series and GPT-5); others refuse it."""
    name = (model or "").lower().rsplit("/", 1)[-1]
    return name.startswith(("o1", "o3", "o4")) or "gpt-5" in name


def openai_effort(model: str | None, level: str | None) -> dict[str, object]:
    """Body fields for OpenAI Chat Completions."""
    if not _on(level) or not openai_reasoning(model):
        return {}
    return {"reasoning_effort": _API[str(level)]}


def chatgpt_effort(level: str | None) -> str | None:
    """``reasoning.effort`` for the ChatGPT card (M12 D2-11), or None to send nothing."""
    if not _on(level):
        return None
    return _API[str(level)]


def openrouter_effort(level: str | None) -> dict[str, object]:
    """Body fields for OpenRouter, which passes ``reasoning.effort`` on to models that think."""
    if not _on(level):
        return {}
    return {"reasoning": {"effort": _API[str(level)]}}


def groq_effort(model: str | None, level: str | None) -> dict[str, object]:
    """Body fields for Groq. Only its reasoning models take a level; Qwen 3 takes
    ``none``/``default`` and GPT-OSS ``low|medium|high``."""
    name = (model or "").lower()
    if "qwen3" in name:
        if not level:
            return {}
        return {"reasoning_effort": "default" if _on(level) else "none"}
    if not _on(level):
        return {}
    if any(k in name for k in ("gpt-oss", "deepseek-r1", "thinking", "reasoning")):
        return {"reasoning_effort": _API[str(level)]}
    return {}


#: DeepSeek thinks unless told not to.
DEEPSEEK_THINKING_OFF: dict[str, object] = {"thinking": {"type": "disabled"}}


def deepseek_thinking(level: str | None) -> dict[str, object]:
    """Body fields that switch DeepSeek's thinking on (at a level) or off."""
    if not _on(level):
        return dict(DEEPSEEK_THINKING_OFF)
    return {"thinking": {"type": "enabled"}, "reasoning_effort": _DEEPSEEK[str(level)]}


def gemini_thinking(model: str | None, level: str | None) -> dict[str, object] | None:
    """``generationConfig.thinkingConfig`` for Gemini, or None to leave the model's default.

    Gemini 2.5 takes a token budget (Flash can switch it off with 0, Pro cannot); Gemini 3 and
    later take ``thinkingLevel`` low or high.
    """
    if not level or level not in EFFORT_LEVELS:
        return None
    found = _GEMINI_VERSION.search((model or "").lower())
    if not found:
        return None
    major, minor = int(found.group(1)), int(found.group(2) or 0)
    name = (model or "").lower()
    if major >= 3:
        return {"thinkingLevel": "high" if level in {"high", "xhigh", "ultra"} else "low"}
    if (major, minor) < (2, 5):
        return None
    if not _on(level):
        return None if "pro" in name else {"thinkingBudget": 0}
    budget = _GEMINI_BUDGET[level]
    if "pro" not in name:
        budget = min(budget, 24576)
    return {"thinkingBudget": budget}


_OLLAMA_THINKERS = ("qwen3", "deepseek-r1", "deepseek-v3.1", "gpt-oss", "magistral", "thinking")


def ollama_think(model: str | None, level: str | None) -> dict[str, object]:
    """Body fields for Ollama: ``think`` for the model families that think, else nothing."""
    name = (model or "").lower()
    if not level or not any(k in name for k in _OLLAMA_THINKERS):
        return {}
    if "gpt-oss" in name:
        # GPT-OSS cannot stop thinking; it takes a level instead.
        return {"think": _API.get(level, "low")}
    return {"think": _on(level)}


def nearest_level(level: str, offered: tuple[str, ...]) -> str:
    """The level of ``offered`` closest to ``level``; a tie goes to the lower one."""
    if level in offered or not offered:
        return level
    index = EFFORT_LEVELS.index(level)
    return min(offered, key=lambda x: (abs(EFFORT_LEVELS.index(x) - index), EFFORT_LEVELS.index(x)))
