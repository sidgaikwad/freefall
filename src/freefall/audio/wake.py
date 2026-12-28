"""Hands-free: the microphone stays open and "Friday, open GitHub" is a request.

  parse(text)     what a sentence says to Freefall: nothing, only its name, or
                  a request
  WakeListener    cuts the open microphone's sound into sentences, has the
                  speech model on this computer write them down, and passes on
                  what was said to Freefall. Everything else is dropped here.

"Friday" is also a day. It is the name only at the start of a sentence, and not
when that sentence goes on about the day ("Friday is fine", "Friday night").
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from .utterance import clean_transcript
from .vad import EnergyVAD

NAME = "friday"
# Said before the name without changing it ("um, Friday, open Mail").
_FILLERS = frozenset("so um uh uhm er hmm oh well and now please yes yeah".split())
# After "Friday": the sentence is about the day.
_DAY = frozenset(
    "is isn't was wasn't will won't would should could can might must has had does works worked sounds seems looks "
    "night morning evening afternoon noon at and or the to through till until after before in on for with of as if then "
    "than when but because so next last i i'm i'll we we're he she they it it's its that's prayer prayers meeting "
    "meetings deadline sale sales plans".split()
)
_MODALS = frozenset("will would could can".split())  # "Friday, can you ..." asks Freefall
_WANTS = frozenset("want need would".split())  # "Friday, I want ..." too
# A request that stops on one of these goes on after the pause.
_OPEN_ENDS = frozenset(
    "a an and or the to for in on at of with from by into about my your this that then open search find play "
    "called named like is".split()
)
# How the speech models also write "stop" when it is all that was said.
_STOPS = frozenset("stock stopped stops top".split())
_SENTENCE_END = re.compile(r"[.?!…。？！]")
_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")


@dataclass(frozen=True)
class Heard:
    """What was said to Freefall. request "": only its name."""

    request: str = ""


def _words(text: str) -> list[tuple[str, int, int]]:
    """Every word in lower case, with where it starts and ends in `text`."""
    return [(m.group().lower().replace("’", "'"), m.start(), m.end()) for m in _WORD.finditer(text)]


def _says_something(text: str) -> bool:
    return any(w not in _FILLERS for w, *_ in _words(text))


def _about_the_day(rest: list[str]) -> bool:
    if not rest:
        return False
    if rest[0][0].isdigit():
        return True
    if rest[0] in _MODALS and rest[1:2] == ["you"]:
        return False
    if rest[0] == "i" and rest[1:2] and rest[1] in _WANTS:
        return False
    return rest[0] in _DAY


def parse(text: str) -> Heard | None:
    """None: not said to Freefall."""
    words = _words(text)
    said = [w for w, *_ in words]
    begins = True  # a sentence starts here
    for i, (word, start, end) in enumerate(words):
        begins = i == 0 or bool(_SENTENCE_END.search(text[words[i - 1][2] : start])) or (begins and said[i - 1] in _FILLERS)
        if word == NAME and begins and not _about_the_day(said[i + 1 :]):
            rest = text[end:].lstrip(" \t\n,.:;!?…-–—").rstrip()
            alone = _words(rest)
            if len(alone) == 1 and alone[0][0] in _STOPS:
                rest = "stop"
            return Heard(rest if _says_something(rest) else "")
    return None


def _other_talk(text: str) -> bool:
    """The start of a sentence that does not begin with the name."""
    said = [w for w, *_ in _words(text)]
    return len(said) >= 3 and NAME not in said[:3]


def goes_on(request: str) -> bool:
    """The pause came in the middle: "open Chrome and search for"."""
    words = _words(request)
    return bool(words) and words[-1][0] in _OPEN_ENDS


class WakeListener:
    """The open microphone. All times are the stream's own, counted in samples.

    say(state, text)  "listening": its name was heard, more is expected;
                      "request": `text` goes to the planner; "idle"
    request(text)     awaited, one at a time
    failed(exc)       the speech model cannot be used: listening has ended
    """

    IDLE_PAUSE_MS = 500  # ends a sentence not (yet) known to be for Freefall
    PAUSE_MS = 1000  # ends one that is
    FOLLOW_S = 5.0  # after only its name, the next sentence may start this late
    GOES_ON_S = 3.0  # and the rest of a request that stopped in the middle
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
        request: Callable[[str], Awaitable[None]],
        failed: Callable[[Exception], Awaitable[None]],
        rate: int = 24000,
    ):
        self._transcribe, self._say, self._request, self._failed = transcribe, say, request, failed
        self.rate = rate
        self.vad = EnergyVAD(rate=rate, hangover_ms=self.IDLE_PAUSE_MS, max_utterance_s=self.MAX_S)
        self.listening = False
        self.closed = False
        self._samples = 0
        self._sentence = 0
        self._began: float | None = None  # when the sentence being said started
        self._ours = False  # that sentence seems to be for Freefall
        self._awaited = False  # it is, whatever its words: Freefall was listening for it
        self._checks: list[float] = []
        self._until: float | None = None  # the next sentence is for Freefall when it starts before this
        self._give_up = 0.0
        self._held = ""  # the start of a request that goes on after a pause
        self._queue: list[tuple[str, int, bytes, bool, bool]] = []  # kind, sentence, sound, ours, awaited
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
                elif event.kind == "end":
                    self._add("end", event.pcm, self._ours, self._awaited)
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
                self._add("expired", b"", False)
        elif not self._ours and self._checks and self.now - self._began >= self._checks[0]:
            self._checks.pop(0)
            self._add("check", self.vad.utterance(), False)

    def _busy(self) -> bool:
        return self._worker is not None and not self._worker.done()

    def _add(self, kind: str, pcm: bytes, ours: bool, awaited: bool = False) -> None:
        if len(self._queue) >= self.MAX_WAITING:  # the computer is behind: other talk goes first
            self._queue.pop(next((i for i, item in enumerate(self._queue) if not item[3]), 0))
        self._queue.append((kind, self._sentence, pcm, ours, awaited))
        if not self._busy():
            self._worker = asyncio.get_running_loop().create_task(self._work())

    async def _work(self) -> None:
        try:
            while self._queue and not self.closed:
                kind, sentence, pcm, _, awaited = self._queue.pop(0)
                if kind == "expired":
                    await self._finish(self._held)
                elif kind == "check":
                    await self._check(sentence, pcm)
                else:
                    await self._ended(pcm, awaited)
        except Exception as exc:
            self.close()
            await self._failed(exc)

    async def _check(self, sentence: int, pcm: bytes) -> None:
        text = clean_transcript(await self._transcribe(pcm))
        if sentence != self._sentence or self._began is None:
            return  # it ended meanwhile: the whole sentence is read next
        heard = parse(text)
        if heard is None:
            if _other_talk(text):
                self._checks.clear()  # read once more, at its end
            return
        if heard.request:  # "Friday" alone may still go on about the day
            self._ours = True
            await self._listen()

    async def _ended(self, pcm: bytes, awaited: bool) -> None:
        """Only a sentence Freefall was waiting for counts without its name. A
        first reading that heard the name, and the whole sentence did not
        ("... told Friday to make the list"), was wrong."""
        text = clean_transcript(await self._transcribe(pcm))
        heard = parse(text)
        if heard is not None:
            self._held = ""  # said again: it starts over
        if heard is not None and heard.request:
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
        self._held, self._until = "", None
        self.vad.hangover_ms = self.IDLE_PAUSE_MS
        if request:
            await self._say("request", request)
            await self._request(request)
        elif was:
            await self._say("idle", "")
