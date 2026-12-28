"""Hands-free: the microphone stays open and "Friday, open GitHub" is a request.

  parse(text)     what a sentence says to Freefall: nothing, only its name, or
                  a request
  cut_in(text)    what a sentence says about the task that runs or just ended;
                  these need no name ("no, that's wrong, open the second one")
  WakeListener    cuts the open microphone's sound into sentences, has the
                  speech model on this computer write them down, and passes on
                  what was said to Freefall. Everything else is dropped here.

"Friday" is also a day. It is the name only at the start of a sentence, or after
a greeting ("hello Friday", "yo, what's up Friday"), and not when that sentence
goes on about the day ("Friday is fine", "Friday night").
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from .utterance import clean_transcript, is_stop
from .vad import EnergyVAD

# With the ways a speech model may spell it.
_NAME = re.compile(r"fr(?:i|y|ie|ye|ee|ei|ai|ey)[-‑]?d(?:ay|ey|ai)")
# Said before the name without changing it ("um, Friday, open Mail").
_FILLERS = frozenset("so um uh uhm er hmm oh well and now please yes yeah ya yep".split())
# Greetings before the name, also as Parakeet wrote them down: "hello Friday"
# came back as "low Friday", "yo, what's up Friday" as "Joe, what's up Friday",
# "what's a Friday" and "what's your pee Friday".
_HAIL = re.compile(
    r"(?:(?:hello|hallo|halo|helo|low|hi|hiya|hey|yo|howdy|excuse me|good (?:morning|afternoon|evening)"
    r"|(?:joe? )?(?:what )*(?:what's|whats|what is) (?:up|upp|app)|(?:what )*what's (?:a|your p\w{0,2})"
    r"|wassup|sup"
    r"|how are you(?: doing)?|how's it going|(?:are )?you there|are you (?:awake|listening)|wake up)(?: |$))+"
)
# Agreeing with someone is not calling: "okay, Friday, at five".
_OKAYS = frozenset("ok okay alright right listen".split())
# After "Friday": the sentence is about the day.
_DAY = frozenset(
    "is isn't was wasn't will won't would should could can might must has had does works worked sounds seems looks "
    "night morning evening afternoon noon at and or the to through till until after before in on for with of as if then "
    "than when but because so next last i i'm i'll we we're he she they it it's its that's prayer prayers meeting "
    "meetings deadline sale sales plans".split()
)
# What still makes it the day after a greeting and "Friday," ("hello, Friday, at five").
_TIMES = frozenset("night morning evening afternoon noon at and or to through till until after before".split())
_MODALS = frozenset("will would could can".split())  # "Friday, can you ..." asks Freefall
_WANTS = frozenset("want need would".split())  # "Friday, I want ..." too
# A request that stops on one of these goes on after the pause.
_OPEN_ENDS = frozenset(
    "a an and or the to for in on at of with from by into about my your this that then open search find play "
    "called named like is".split()
)
# How the speech models also write "stop" when it is all that was said.
_STOPS = frozenset("stock stopped stops top".split())
# Cutting in on a task. A name is not needed, so the words have to sound like
# it: another person or a television is heard too.
_CUTS = frozenset("no nope nah stop wait abort cancel actually sorry".split())
_NOS = frozenset(("no", "nope", "nah"))
_CUT_PAIRS = frozenset(("hold on", "never mind", "i said", "i meant", "i mean"))
_HALTS = frozenset(("stop", "wait", "abort", "cancel", "hold on", "never mind"))
_SOFT = frozenset("hey ok okay but".split())
_FOLLOWS = frozenset("now then also next again".split())  # after a task: "now open the first one"
_ACTS = frozenset(
    "open close click press search play scroll type use find show pick choose select switch write delete copy save "
    "try send".split()
)
_ACT_PAIRS = frozenset(("go to", "go back", "do the", "do that", "do this", "do it"))
_WRONG = re.compile(
    r"(?:(?:that|this|it)(?:'s| is| was) (?:all )?"
    r"(?:wrong|incorrect|not (?:right|it|what i \w+(?: for)?)|the wrong \w+)"
    r"|(?:that|this|it) (?:isn't|wasn't) (?:right|it|what i \w+(?: for)?)"
    r"|not (?:that|this)(?: one|$)|wrong(?: (?:one|page|app|tab|window|site|video|channel|file|folder|button))?"
    r"|you're doing (?:it|that|this) wrong)(?= |$)"
)
_THE_ONE = re.compile(r"(?:the|that|this) (?:\w+ )?ones?(?= |$)")
_SENTENCE_END = re.compile(r"[.?!…。？！]")
_AFTER_NAME = " \t\n,.:;!?…-–—"
_PAUSES = frozenset(",.:;!?…-–—")
_WORD = re.compile(r"fr[iy]e?[-‑]day\b|[^\W_]+(?:['’][^\W_]+)*", re.I)


@dataclass(frozen=True)
class Heard:
    """What was said to Freefall. request "": only its name, or only that the
    task is wrong. cuts: it is about the task that runs or just ended, which
    stops. sure: whatever comes after these words, that task is wrong."""

    request: str = ""
    cuts: bool = False
    sure: bool = False


def _words(text: str) -> list[tuple[str, int, int]]:
    """Every word in lower case, with where it starts and ends in `text`."""
    return [(m.group().lower().replace("’", "'"), m.start(), m.end()) for m in _WORD.finditer(text)]


def _says_something(text: str) -> bool:
    return any(w not in _FILLERS for w, *_ in _words(text))


def _calls(before: list[str]) -> tuple[bool, bool]:
    """Whether the name may follow these words, the start of its sentence, and
    whether they greet it."""
    said = " ".join(w for w in before if w not in _FILLERS and w not in _OKAYS)
    hails = _HAIL.fullmatch(said) is not None
    return not said or hails, hails


def _about_the_day(rest: list[str], greeted: bool = False) -> bool:
    if not rest:
        return False
    if rest[0][0].isdigit():
        return True
    if greeted:  # "hello Friday, is it going to rain?"
        return rest[0] in _TIMES
    if rest[0] in _MODALS and rest[1:2] == ["you"]:
        return False
    if rest[0] == "i" and rest[1:2] and rest[1] in _WANTS:
        return False
    return rest[0] in _DAY


def parse(text: str) -> Heard | None:
    """None: not said to Freefall."""
    words = _words(text)
    said = [w for w, *_ in words]
    first = 0  # where the sentence starts
    for i, (word, start, end) in enumerate(words):
        if i and _SENTENCE_END.search(text[words[i - 1][2] : start]):
            first = i
        if not _NAME.fullmatch(word):
            continue
        begins, hails = _calls(said[first:i])
        if begins and not _about_the_day(said[i + 1 :], hails and text[end : end + 1] in _PAUSES):
            rest = text[end:].lstrip(_AFTER_NAME).rstrip()
            if _after_name(rest) is not None and (again := parse(rest)) is not None:
                return again  # called twice: "hello Friday, yeah, what's up Friday"
            alone = _words(rest)
            if len(alone) == 1 and alone[0][0] in _STOPS:
                rest = "stop"
            return Heard(rest if _says_something(rest) else "")
    return None


def cut_in(text: str, turn: str, named: bool = False) -> Heard | None:
    """What a sentence says about a task. None: nothing, it is other talk.

    turn: that task "runs", was just "stopped" by the user, or is just "done".
    named: the sentence began with the name, which is left out of `text`."""
    said = [w for w, *_ in _words(text)]
    opened: set[str] = set()
    i = 0
    while i < len(said):
        pair = " ".join(said[i : i + 2])
        if pair in _CUT_PAIRS:
            opened.add(pair)
            i += 2
        elif said[i] in _CUTS | _SOFT | _FILLERS | _FOLLOWS:
            opened.add(said[i])
            i += 1
        else:
            break
    rest = said[i:]
    says = " ".join(rest)
    if is_stop(text) or not rest and (opened & _HALTS or said.count("no") > 1 or (named and "no" in opened)):
        return Heard("stop", cuts=True) if turn == "runs" else None
    if wrong := _WRONG.match(says):
        more = [w for w in says[wrong.end() :].split() if w not in _CUTS | _SOFT | _FILLERS]
        return Heard(text if more else "", cuts=True, sure=True)
    acts = bool(rest) and (rest[0] in _ACTS or " ".join(rest[:2]) in _ACT_PAIRS)
    this = acts or bool(_THE_ONE.match(says))
    if (
        (opened & (_CUTS | _CUT_PAIRS) and (this or rest[:1] == ["not"]))
        or (this and said[-1] == "instead")
        or (this and turn == "stopped")
        or (acts and turn == "done" and opened & _FOLLOWS)
    ):
        return Heard(text, cuts=True)
    return None


def _after_name(text: str) -> str | None:
    """The words after the name when `text` begins with it, also the ones
    `parse` takes for talk about the day ("Friday, that's wrong")."""
    words = _words(text)
    for i, (word, _, end) in enumerate(words):
        if _NAME.fullmatch(word):
            return text[end:].lstrip(_AFTER_NAME) if _calls([w for w, *_ in words[:i]])[0] else None
    return None


def _read(text: str, turn: str) -> Heard | None:
    heard = parse(text)
    if not turn or (heard is not None and not heard.request):
        return heard
    named = heard.request if heard is not None else _after_name(text)
    return cut_in(text if named is None else named, turn, named is not None) or heard


def _other_talk(text: str) -> bool:
    """The start of a sentence that does not begin with the name."""
    said = [w for w, *_ in _words(text)]
    return len(said) >= 3 and not any(_NAME.fullmatch(w) for w in said[:3]) and not _calls(said)[0]


def goes_on(request: str) -> bool:
    """The pause came in the middle: "open Chrome and search for"."""
    words = _words(request)
    return bool(words) and words[-1][0] in _OPEN_ENDS


@dataclass(frozen=True)
class _Piece:
    """A sentence, or its start, waiting to be read."""

    kind: str  # "check": still being said, "end", or "expired": nothing came
    sentence: int = 0
    pcm: bytes = b""
    ours: bool = False  # it seems to be for Freefall
    awaited: bool = False  # it is, whatever its words: Freefall was listening for it
    turn: str = ""  # `cut_in`, as the sentence began
    began: float = 0.0


class WakeListener:
    """The open microphone. All times are the stream's own, counted in samples.

    say(state, text)     "listening": its name was heard, more is expected;
                         "request": `text` goes to the planner; "idle"
    request(text, cuts)  awaited, one at a time. cuts: it is about the task
                         that runs or just ended
    failed(exc)          the speech model cannot be used: listening has ended
    turn()               what `cut_in` may be about now, "" for nothing
    cut()                awaited: the task that runs is wrong and stops at
                         once; what to do instead may follow as a request
    """

    IDLE_PAUSE_MS = 500  # ends a sentence not (yet) known to be for Freefall
    PAUSE_MS = 1000  # ends one that is
    FOLLOW_S = 5.0  # after only its name, the next sentence may start this late
    GOES_ON_S = 3.0  # and the rest of a request that stopped in the middle
    NO_S = 2.5  # "No." and, this much later, what to do instead
    GIVE_UP_S = 15.0  # listening never waits longer than this for words
    # A sentence still being said is read at these ages, so the overlay answers
    # to the name at once. After that it waits for the end.
    CHECKS_S = (0.8, 1.4, 2.2, 3.2)
    MAX_S = 40.0
    MAX_WAITING = 3

    def __init__(
        self,
        transcribe: Callable[[bytes], Awaitable[str]],
        say: Callable[[str, str], Awaitable[None]],
        request: Callable[[str, bool], Awaitable[None]],
        failed: Callable[[Exception], Awaitable[None]],
        rate: int = 24000,
        turn: Callable[[], str] = lambda: "",
        cut: Callable[[], Awaitable[None]] | None = None,
    ):
        self._transcribe, self._say, self._request, self._failed = transcribe, say, request, failed
        self._turn_now, self._cut = turn, cut
        self.rate = rate
        self.vad = EnergyVAD(rate=rate, hangover_ms=self.IDLE_PAUSE_MS, max_utterance_s=self.MAX_S)
        self.listening = False
        self.closed = False
        self._samples = 0
        self._sentence = 0
        self._began: float | None = None  # when the sentence being said started
        self._ours = self._awaited = False  # that sentence, as in _Piece
        self._turn = ""
        self._checks: list[float] = []
        self._until: float | None = None  # the next sentence is for Freefall when it starts before this
        self._give_up = 0.0
        self._held = ""  # the start of a request that goes on after a pause
        self._cuts = False  # the request being put together is about a task
        self._no: tuple[str, float] | None = None  # a "No." on its own, and when
        self._queue: list[_Piece] = []
        self._worker: asyncio.Task | None = None

    @property
    def now(self) -> float:
        return self._samples / self.rate

    def feed(self, pcm: bytes) -> None:
        step = self.rate // 25 * 2  # 40 ms: the detector judges each piece as one
        for i in range(0, len(pcm), step):
            if self.closed:
                return
            piece = pcm[i : i + step]
            self._samples += len(piece) // 2
            for event in self.vad.feed(piece, emit_speech=False):
                if event.kind == "start":
                    self._sentence += 1
                    self._began, self._checks = self.now, list(self.CHECKS_S)
                    self._ours = self._awaited = self._until is not None
                    self._until = None
                    self._turn = self._turn_now()
                elif event.kind == "end":
                    began = self._began or 0.0
                    self._add(_Piece("end", self._sentence, event.pcm, self._ours, self._awaited, self._turn, began))
                    self._began, self._ours, self._awaited = None, False, False
            self._due()

    def close(self) -> None:
        """The microphone closed: what was not a request yet is dropped."""
        self.closed = True
        self._queue.clear()
        if self._busy() and self._worker is not asyncio.current_task():
            self._worker.cancel()

    def _due(self) -> None:
        if self._busy():
            return
        if self._began is None:
            if self._until is not None and self.now >= self._until:
                self._until = None
                self._add(_Piece("expired"))
        elif not self._ours and self._checks and self.now - self._began >= self._checks[0]:
            self._checks.pop(0)
            self._add(_Piece("check", self._sentence, self.vad.utterance(), turn=self._turn, began=self._began))

    def _busy(self) -> bool:
        return self._worker is not None and not self._worker.done()

    def _add(self, piece: _Piece) -> None:
        if len(self._queue) >= self.MAX_WAITING:  # the computer is behind: other talk goes first
            self._queue.pop(next((i for i, item in enumerate(self._queue) if not item.ours), 0))
        self._queue.append(piece)
        if not self._busy():
            self._worker = asyncio.get_running_loop().create_task(self._work())

    async def _work(self) -> None:
        try:
            while self._queue and not self.closed:
                piece = self._queue.pop(0)
                if piece.kind == "expired":
                    await self._finish(self._held)
                elif piece.kind == "check":
                    await self._check(piece)
                else:
                    await self._ended(piece)
        except Exception as exc:
            self.close()
            await self._failed(exc)

    async def _text(self, piece: _Piece) -> str:
        text = clean_transcript(await self._transcribe(piece.pcm))
        if self._no is not None and piece.began - self._no[1] <= self.NO_S:
            return f"{self._no[0]} {text}"
        return text

    async def _check(self, piece: _Piece) -> None:
        text = await self._text(piece)
        if piece.sentence != self._sentence or self._began is None:
            return  # it ended meanwhile: the whole sentence is read next
        heard = _read(text, piece.turn)
        if heard is None:
            if _other_talk(text):
                self._checks.clear()  # read once more, at its end
            return
        if heard.sure:
            # The wrong thing stops now, not when the sentence is over.
            self._ours = self._awaited = True
            await self._wrong()
            await self._listen()
        elif heard.request and not heard.cuts:  # "Friday" alone may still go on about the day
            self._ours = True
            await self._listen()

    async def _wrong(self) -> None:
        self._cuts = True
        if self._cut is not None:
            await self._cut()

    async def _ended(self, piece: _Piece) -> None:
        """Only a sentence Freefall was waiting for counts without its name. A
        first reading that heard the name, and the whole sentence did not
        ("... told Friday to make the list"), was wrong."""
        text, awaited = await self._text(piece), piece.awaited
        heard = _read(text, piece.turn)
        said = {w for w, *_ in _words(text)}
        no = heard is None and piece.turn == "runs" and said & _NOS and not said - _CUTS - _SOFT - _FILLERS
        self._no = (text, self.now) if no else None
        if heard is not None:
            self._held = ""  # said again: it starts over
            self._cuts = self._cuts or heard.cuts
        if heard is not None and heard.cuts and not heard.request:
            await self._wrong()
            await self._wait(self.FOLLOW_S)  # what to do instead
        elif heard is not None and heard.request:
            await self._decide(heard.request)
        elif heard is not None:
            await self._wait(self.FOLLOW_S)
        elif awaited and _says_something(text):
            await self._decide(f"{self._held} {text}".strip())
        elif awaited:
            await self._wait(self.GOES_ON_S)  # a cough or an "um": still listening
        elif self._until is None and not self._ours:
            await self._finish("")

    async def _decide(self, request: str) -> None:
        if goes_on(request) and request != self._held:
            self._held = request
            await self._wait(self.GOES_ON_S)
        else:
            await self._finish(request)

    async def _wait(self, seconds: float) -> None:
        """The next sentence is for Freefall. It may have started already."""
        await self._listen()
        if self._began is not None:
            self._ours = self._awaited = True
        else:
            self._until = min(self.now + seconds, self._give_up)

    async def _listen(self) -> None:
        self.vad.hangover_ms = self.PAUSE_MS
        if not self.listening:
            self.listening = True
            self._give_up = self.now + self.GIVE_UP_S
            await self._say("listening", "")

    async def _finish(self, request: str) -> None:
        was, self.listening = self.listening, False
        cuts, self._cuts = self._cuts, False
        self._held, self._until = "", None
        self.vad.hangover_ms = self.IDLE_PAUSE_MS
        if request:
            await self._say("request", request)
            await self._request(request, cuts)
        elif was:
            await self._say("idle", "")
