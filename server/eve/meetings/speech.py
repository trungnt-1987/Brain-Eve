# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""From what the listening service heard to the lines of a meeting (v0.1.30).

Pure functions, no network and no database. A long sound is heard in stretches that overlap a
little. This module finds what a stretch left out (silence, or speech the service skipped),
removes sentences it said over and over, joins the stretches, links the voices of neighbouring
stretches by what both heard in the overlap, and builds the lines people read.

Times are milliseconds from the start of the meeting.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

#: A silence this long is heard again on its own: the real trial lost a sentence in 21 s.
GAP_MS = 8_000
#: Sound given on both sides of such a silence, to know the voices again.
GAP_CONTEXT_MS = 15_000
#: Two voices are the same person when both stretches heard them speak together this long.
LINK_MS = 1_000
_LINK_SHARE = 0.6
#: A line ends at the end of a sentence once it has this many words, and always at the most.
_LINE_WORDS = 30
_LINE_MOST = 80
_LINE_PAUSE_MS = 3_000
#: The same words again and again: this many in a row are no longer people talking.
_LOOP_WORDS = 24
_LOOP_LONG = 40
_LOOP_LONGEST = 200
#: Nobody says more words in a second; an answer with more is not read to its end.
_WORDS_MOST = 10
#: The service tells 8 people apart; voices past this many in one answer count as one.
_VOICES_MOST = 20


@dataclass(frozen=True)
class Word:
    """One word, with its punctuation."""

    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Turn:
    """What one voice said without a break. ``voice`` is the service's own label."""

    voice: str
    words: tuple[Word, ...]


@dataclass(frozen=True)
class Line:
    """One line of the meeting. ``voice`` is None when nobody knows who spoke."""

    start: int
    end: int
    voice: int | None
    text: str


@dataclass(frozen=True)
class Stretch:
    """One heard stretch. ``keep`` is the part of it that counts; the rest is overlap."""

    start: int
    end: int
    keep_start: int
    keep_end: int
    turns: tuple[Turn, ...]


@dataclass
class Joined:
    """All stretches as one."""

    lines: list[Line] = field(default_factory=list)
    #: Voice that may be the same person as an earlier one, but is not sure enough to join.
    alike: dict[int, int] = field(default_factory=dict)


# ---------------------------------------------------------------------------- reading
def _ms(value: Any) -> int | None:
    """``"1.120s"`` as milliseconds. The service leaves out a zero."""
    if value is None:
        return 0
    try:
        return round(float(str(value).removesuffix("s")) * 1000)
    except (ValueError, OverflowError):  # "Infinity"
        return None


def read_answer(payload: Any, offset: int, length: int) -> list[Turn]:
    """The turns in an answer of Gemini Transcribe, with ``offset`` added to every time.

    Words the service places outside the sound (it does when it starts to repeat itself) are
    left out: they would cover a stretch nobody heard.
    """
    turns: list[Turn] = []
    voices: set[str] = set()
    room = length * _WORDS_MOST // 1_000 + 100
    candidates = payload.get("candidates") if isinstance(payload, dict) else None
    first = candidates[0] if isinstance(candidates, list) and candidates else None
    content = first.get("content") if isinstance(first, dict) else None
    parts = content.get("parts") if isinstance(content, dict) else None
    for part in parts if isinstance(parts, list) else []:
        heard = part.get("audioTranscription") if isinstance(part, dict) else None
        if not isinstance(heard, dict):
            continue
        words: list[Word] = []
        items = heard.get("words")
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            text = clean(str(item.get("word") or ""))
            start, end = _ms(item.get("startOffset")), _ms(item.get("endOffset"))
            if not text or start is None or end is None or not 0 <= start <= length + 1_000:
                continue
            if room <= 0:
                break
            room -= 1
            words.append(Word(offset + start, offset + max(start, end), text))
        if words:
            voice = clean(str(heard.get("speakerLabel") or ""))[:40]
            if len(voices) < _VOICES_MOST:
                voices.add(voice)
            turns.append(Turn(voice if voice in voices else "", tuple(words)))
    return sorted(turns, key=lambda t: t.words[0].start)


#: Joins the parts of one emoji: "👩‍💻" is a woman, this and a computer.
_JOINER = "\u200d"
_SKIN = range(0x1F3FB, 0x1F400)
_JOINED = re.compile(rf"(?<=([^{_JOINER}])){_JOINER}+(?=(.))")


def clean(text: str, most: int | None = None) -> str:
    """One line of visible characters: control and direction marks are dropped, and so are the
    two code points XML, a Word file that is, cannot hold. What joins the parts of one emoji
    stays between them (QA24-02), nowhere else. ``most``: cut to this many characters."""
    kept = "".join(
        " " if ch.isspace() else ch
        for ch in text
        if ch.isspace()
        or ch == _JOINER
        or (unicodedata.category(ch) not in ("Cc", "Cf", "Co", "Cs") and ch not in "\ufffe\uffff")
    )
    kept = _JOINED.sub(lambda m: _JOINER if _emoji(m[1]) and _emoji(m[2], after=True) else "", kept)
    line = " ".join(kept.strip(_JOINER).split())
    return line[:most].rstrip(f" {_JOINER}")


def _emoji(ch: str, after: bool = False) -> bool:
    """Whether an emoji part may end with ``ch`` (``after``: start with it)."""
    if ch == "↔" or (ord(ch) > 0x2190 and unicodedata.category(ch) == "So"):
        return True
    return not after and (ch == "\ufe0f" or ord(ch) in _SKIN)


def dump(turns: Iterable[Turn]) -> list[Any]:
    """Turns as plain lists, for a JSON column."""
    return [[t.voice, [[w.start, w.end, w.text] for w in t.words]] for t in turns]


def load(data: list[Any]) -> list[Turn]:
    """The other way round."""
    return [Turn(voice, tuple(Word(*w) for w in words)) for voice, words in data]


# ---------------------------------------------------------------------------- checking
_BARE = re.compile(r"\W+")


def _bare(text: str) -> str:
    return _BARE.sub("", text.casefold())


def _without(turns: Sequence[Turn], drop: set[int]) -> list[Turn]:
    out, at = [], 0
    for turn in turns:
        kept = tuple(w for k, w in enumerate(turn.words, at) if k not in drop)
        at += len(turn.words)
        if kept:
            out.append(Turn(turn.voice, kept))
    return out


def without_loops(turns: Sequence[Turn]) -> list[Turn]:
    """Drop words said over and over in a row (a known fault of these services).

    The first time stays. Short repeats people really say ("vâng, vâng, vâng") stay too.
    """
    said = [_bare(w.text) for t in turns for w in t.words]
    drop: set[int] = set()
    for size in range(4, min(_LOOP_LONGEST, len(said) // 2) + 1):
        need = size if size >= _LOOP_LONG else max(_LOOP_WORDS, 2 * size)
        run = 0
        for k in range(size, len(said) + 1):
            if k < len(said) and said[k] == said[k - size]:
                run += 1
                continue
            if run >= need:
                drop.update(range(k - run, k))
            run = 0
    return _without(turns, drop) if drop else list(turns)


def gaps(turns: Iterable[Turn], start: int, end: int, least: int = GAP_MS) -> list[tuple[int, int]]:
    """Stretches between ``start`` and ``end`` where no word was heard for ``least`` ms."""
    out = []
    at = start
    for word in sorted((w for t in turns for w in t.words), key=lambda w: w.start):
        if word.start >= end:
            break
        if word.start - at >= least:
            out.append((at, word.start))
        at = max(at, word.end)
    if end - at >= least:
        out.append((at, end))
    return out


# ---------------------------------------------------------------------------- joining
def _between(turns: Iterable[Turn], start: int, end: int) -> list[Turn]:
    """Words whose middle lies in the stretch, so a cut never takes a word twice."""
    out = []
    for turn in turns:
        kept = tuple(w for w in turn.words if start <= (w.start + w.end) // 2 < end)
        if kept:
            out.append(Turn(turn.voice, kept))
    return out


_Spans = dict[Any, list[tuple[int, int]]]


def _spans(turns: Iterable[Turn], start: int, end: int) -> _Spans:
    out: _Spans = defaultdict(list)
    for turn in _between(turns, start, end):
        for word in turn.words:
            out[turn.voice].append((word.start, word.end))
    return out


def _together(a: list[tuple[int, int]], b: list[tuple[int, int]]) -> int:
    return sum(max(0, min(e1, e2) - max(s1, s2)) for s1, e1 in a for s2, e2 in b)


def link(old: _Spans, new: _Spans) -> tuple[dict[Any, Any], dict[Any, Any]]:
    """Which new voice is which old one, by who spoke at the same moments of the same sound.

    Returns the sure ones and the ones that only look alike.
    """
    shares = {(a, b): _together(old[a], new[b]) for a in old for b in new}
    # How long each new voice spoke while anyone was heard before.
    known = {b: sum(shares[a, b] for a in old) for b in new}
    pairs = sorted(shares, key=lambda p: (-shares[p], str(p)))
    sure: dict[Any, Any] = {}
    alike: dict[Any, Any] = {}
    for a, b in pairs:
        shared = shares[a, b]
        if shared <= 0 or b in sure or b in alike:
            continue
        enough = shared >= LINK_MS and shared >= _LINK_SHARE * known[b]
        if enough and a not in sure.values():
            sure[b] = a
        elif shared >= LINK_MS // 3:
            alike[b] = a
    return sure, alike


class Joiner:
    """Adds heard stretches to a meeting one after the other."""

    def __init__(self, lines: Iterable[Line] = (), next_voice: int = 1) -> None:
        self._known = [
            Turn(str(line.voice), (Word(line.start, line.end, line.text),))
            for line in lines
            if line.voice is not None
        ]
        self._next = next_voice
        self._said: list[tuple[int | None, tuple[Word, ...]]] = []
        self.alike: dict[int, int] = {}

    def add(self, stretch: Stretch, *, new_voices: bool = True) -> None:
        """Take the kept part of a stretch. With ``new_voices`` off, a voice that cannot be
        linked stays unknown instead of becoming one more person."""
        sure: dict[str, str] = {}
        alike: dict[str, str] = {}
        # Both sides together first; then each alone, because the two sides may have been heard
        # apart and know the same person under two numbers.
        for start, end in (
            (stretch.start, stretch.end),
            (stretch.start, stretch.keep_start),
            (stretch.keep_end, stretch.end),
        ):
            new = _spans(stretch.turns, start, end)
            for known in sure:
                new.pop(known, None)
            more, maybe = link(_spans(self._known, start, end), new)
            sure |= {b: a for b, a in more.items() if a not in sure.values()}
            alike = maybe | alike
        voices: dict[str, int | None] = {new: int(before) for new, before in sure.items()}
        for turn in _between(stretch.turns, stretch.keep_start, stretch.keep_end):
            if turn.voice not in voices:
                if new_voices:
                    voices[turn.voice] = self._next
                    if turn.voice in alike:
                        self.alike[self._next] = int(alike[turn.voice])
                    self._next += 1
                else:
                    voices[turn.voice] = None
            self._said.append((voices[turn.voice], turn.words))
        # The whole stretch, overlap included: the next one is linked against it.
        for turn in stretch.turns:
            voice = voices.get(turn.voice)
            if voice is not None:
                self._known.append(Turn(str(voice), turn.words))

    def lines(self) -> list[Line]:
        """Everything added, as lines in the order it was said."""
        out: list[Line] = []
        voice: int | None = None
        words: list[Word] = []

        def flush() -> None:
            if words:
                text = " ".join(w.text for w in words)
                out.append(Line(words[0].start, max(w.end for w in words), voice, text))
                words.clear()

        for who, said in sorted(self._said, key=lambda s: s[1][0].start):
            if who != voice or who is None:
                flush()
                voice = who
            for word in said:
                if words and (
                    word.start - words[-1].end >= _LINE_PAUSE_MS
                    or len(words) >= _LINE_MOST
                    or (len(words) >= _LINE_WORDS and words[-1].text[-1] in ".?!…")
                ):
                    flush()
                words.append(word)
        flush()
        return out


def join(main: Sequence[Stretch], again: Sequence[Stretch] = ()) -> Joined:
    """Join the stretches of a whole meeting; ``again`` are silences heard a second time."""
    joiner = Joiner()
    for stretch in sorted(main, key=lambda s: s.start):
        joiner.add(stretch)
    for stretch in sorted(again, key=lambda s: s.start):
        joiner.add(stretch, new_voices=False)
    return Joined(joiner.lines(), joiner.alike)


# ---------------------------------------------------------------------------- the dictionary
def corrector(terms: Iterable[tuple[str, Iterable[str]]]) -> re.Pattern[str] | None:
    """A pattern for every misheard form, longest first (see :func:`correct`)."""
    forms = {clean(h).casefold() for _, heard in terms for h in heard if clean(h)}
    if not forms:
        return None
    ordered = sorted(forms, key=lambda f: (-len(f), f))
    body = "|".join(r"\s+".join(re.escape(p) for p in f.split(" ")) for f in ordered)
    return re.compile(rf"(?<!\w)(?:{body})(?!\w)", re.IGNORECASE)


def correct(text: str, terms: Sequence[tuple[str, Sequence[str]]]) -> str:
    """Put the right word where a known misheard form stands as a whole word."""
    pattern = corrector(terms)
    if pattern is None:
        return text
    right = {clean(h).casefold(): word for word, heard in terms for h in heard}
    return pattern.sub(lambda m: right.get(clean(m[0]).casefold(), m[0]), text)


# ---------------------------------------------------------------------------- who is who
@dataclass(frozen=True)
class Guess:
    """A name Eve offers for a voice, with the reason shown next to it."""

    person: str
    #: Times this voice answered right after the name was called.
    answered: int
    #: The voice said its own name.
    introduced: bool


_SELF = r"(?:em|tôi|mình|tớ|cháu|tui)\s+(?:tên\s+là|là|tên)\s+(?:\w+\s+){0,2}?"
_ANSWER_MS = 4_000


def guess(lines: Sequence[Line], people: Sequence[tuple[str, str]]) -> dict[int, Guess]:
    """Names for voices, only from what was said: someone calls a name and another voice
    answers at once, or a voice says its own name. ``people`` are (id, name) pairs.

    The trial with a Model named 2 of 13 voices right and 1 wrong, so this only offers a name
    with two signs and no rival; the owner decides in any case.
    """
    called: dict[str, str] = {}
    twice: set[str] = set()
    for pid, name in people:
        words = clean(name).split(" ")
        short = words[-1]
        if len(short) < 2 or not short[0].isupper():
            continue
        if short in called:
            twice.add(short)
        called[short] = pid
    names = {short: pid for short, pid in called.items() if short not in twice}
    if not names:
        return {}
    any_name = "|".join(re.escape(n) for n in sorted(names, key=lambda n: (-len(n), n)))
    mention = re.compile(rf"(?<!\w)(?:{any_name})(?!\w)")
    self_said = re.compile(rf"(?<!\w)(?i:{_SELF})({any_name})(?!\w)")
    votes: dict[tuple[int, str], int] = defaultdict(int)
    answers: dict[tuple[int, str], int] = defaultdict(int)
    intro: set[tuple[int, str]] = set()
    turns: list[Line] = []
    for line in lines:
        if turns and turns[-1].voice == line.voice:
            last = turns.pop()
            line = Line(last.start, line.end, line.voice, f"{last.text} {line.text}")
        turns.append(line)
    for k, turn in enumerate(turns):
        if turn.voice is None:
            continue
        for said in self_said.finditer(turn.text):
            intro.add((turn.voice, names[said[1]]))
            votes[turn.voice, names[said[1]]] += 4
        found = {names[m[0]] for m in mention.finditer(turn.text)}
        for pid in found:
            votes[turn.voice, pid] -= 1  # people rarely call themselves by name
        after = turns[k + 1] if k + 1 < len(turns) else None
        if (
            len(found) == 1
            and after is not None
            and after.voice is not None
            and after.start - turn.end <= _ANSWER_MS
        ):
            pid = found.pop()
            votes[after.voice, pid] += 1
            answers[after.voice, pid] += 1
    out: dict[int, Guess] = {}
    for (voice, pid), score in votes.items():
        # Several voices may be one person, but one voice never two.
        rival = max((s for (v, p), s in votes.items() if v == voice and p != pid), default=0)
        if score >= 2 and score - rival >= 2:
            out[voice] = Guess(pid, answers[voice, pid], (voice, pid) in intro)
    return out
