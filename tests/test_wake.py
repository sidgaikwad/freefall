"""Hands-free: "Friday, open GitHub" from an open microphone. No model and
no microphone: a stand-in for the speech model knows which words each made-up
sound stands for, and writes down as many of them as were said so far."""

import array
import asyncio

import pytest

from freefall.audio.wake import WakeListener, goes_on, parse

RATE = 24000
CHUNK = RATE // 25  # 40 ms


@pytest.mark.parametrize(
    "text, request_",
    [
        ("Friday, open GitHub in Chrome.", "open GitHub in Chrome."),
        ("Friday. Open YouTube", "Open YouTube"),
        ("friday what is on my screen?", "what is on my screen?"),
        ("Um, Friday open Mail", "open Mail"),
        ("Friday stop", "stop"),
        ("Friday Stock.", "stop"),
        ("Friday, stock prices today", "stock prices today"),
        ("Friday, can you open my mail?", "can you open my mail?"),
        ("Friday I want to see my calendar", "I want to see my calendar"),
        ("I was telling him about it. Friday, what's the time", "what's the time"),
        ("Friday is fine. Friday, open Mail", "open Mail"),
        ("Friday, search YouTube for Friday Night Lights", "search YouTube for Friday Night Lights"),
        ("Friday", ""),
        ("Friday.", ""),
        ("Friday, um", ""),
    ],
)
def test_said_to_freefall(text, request_):
    heard = parse(text)
    assert heard is not None and heard.request == request_


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Open GitHub in Chrome",
        "Friday is a good day for the meeting.",
        "Friday night we are going out",
        "Friday the 13th",
        "Friday 13 is fine",
        "Friday would be better",
        "Friday I went to the shop",
        "Let's meet on Friday, open the door",
        "Friday's plan is ready",
        "Every Friday open house",
        "Hey Friday, open GitHub",  # the name is "Friday" and nothing else
    ],
)
def test_the_day_is_not_the_name(text):
    assert parse(text) is None


def test_a_request_that_stops_in_the_middle_goes_on():
    assert goes_on("open Chrome and search for") and goes_on("Open")
    assert not goes_on("open GitHub") and not goes_on("")


class Room:
    """An open microphone in a quiet room, and what the listener makes of it."""

    def __init__(self):
        self.words = {}
        self.events, self.requests, self.failures = [], [], []
        self.read = 0
        self.broken = False
        self.w = WakeListener(self.transcribe, self.say, self.request, self.failed, rate=RATE)

    async def transcribe(self, pcm):
        self.read += 1
        if self.broken:
            raise RuntimeError("no model")
        samples = array.array("h", pcm)
        out = []
        for level, (words, seconds) in self.words.items():
            said = sum(1 for s in samples if s == level) * 2 / RATE  # the square wave is high half the time
            if said:
                out += words[: round(len(words) * min(1, said / seconds + 0.05))]
        return " ".join(out)

    async def say(self, state, text):
        self.events.append((state, text) if text else state)

    async def request(self, text):
        self.requests.append(text)

    async def failed(self, exc):
        self.failures.append(str(exc))

    async def sound(self, seconds, level):
        for _ in range(round(seconds * 25)):
            self.w.feed(array.array("h", [level, -level] * (CHUNK // 2)).tobytes())
            for _ in range(6):
                await asyncio.sleep(0)

    async def speak(self, text, pause=1.4):
        words = text.split()
        level = 4000 + 10 * len(self.words)
        seconds = max(0.4, 0.3 * len(words))
        self.words[level] = (words, seconds)
        await self.sound(seconds, level)
        await self.sound(pause, 3)


def room(*said):
    async def run():
        r = Room()
        await r.sound(0.5, 3)
        for s in said:
            await (r.speak(*s) if isinstance(s, tuple) else r.speak(s) if isinstance(s, str) else r.sound(s, 3))
        return r

    return asyncio.run(run())


def test_a_request_in_one_breath():
    r = room("Friday open GitHub in Chrome")
    assert r.requests == ["open GitHub in Chrome"]
    assert r.events == ["listening", ("request", "open GitHub in Chrome")]


def test_the_overlay_answers_before_the_sentence_ends():
    async def run():
        r = Room()
        await r.sound(0.5, 3)
        await r.speak("Friday open GitHub in Chrome and then scroll down a bit", pause=0)
        return r

    r = asyncio.run(run())
    assert r.events == ["listening"] and r.requests == []


@pytest.mark.parametrize("pause", [0.3, 0.7, 1.4, 4.0])
def test_a_pause_after_the_name(pause):
    r = room(("Friday", pause), "open YouTube")
    assert r.requests == ["open YouTube"]
    assert r.events == ["listening", ("request", "open YouTube")]


def test_only_the_name_and_then_nothing():
    r = room("Friday", 8.0, "open the window please")
    assert r.events == ["listening", "idle"] and r.requests == []


def test_a_pause_in_the_middle_of_a_request():
    r = room(("Friday open Chrome and search for", 2.0), "gaming channels")
    assert r.requests == ["open Chrome and search for gaming channels"]


def test_a_request_that_never_goes_on_still_runs():
    r = room("Friday show me what this is", 5.0)
    assert r.requests == ["show me what this is"]


def test_an_um_does_not_use_up_the_turn():
    r = room(("Friday", 1.4), ("um", 1.4), "open Mail")
    assert r.requests == ["open Mail"]


def test_other_talk_is_dropped_and_never_shown():
    r = room("so what did you do at the weekend", "Friday is fine for me", "open the door will you")
    assert r.events == [] and r.requests == []


def test_a_first_reading_that_was_wrong_starts_nothing():
    """Dictating "I told Friday to make the list": the first second was read
    as "Friday, make the list", the whole sentence was not."""

    async def run():
        r = Room()
        whole = r.transcribe

        async def transcribe(pcm):
            text = await whole(pcm)
            early = text.startswith("so I told") and len(pcm) < RATE * 2 * 2.5
            return "Friday make the list" if early else text

        r.w._transcribe = transcribe
        await r.sound(0.5, 3)
        await r.speak("so I told Friday to make the list of all the companies on GitHub today")
        await r.speak("Friday open Mail")
        return r

    r = asyncio.run(run())
    assert r.events[:2] == ["listening", "idle"]
    assert r.requests == ["open Mail"]


def test_requests_one_after_the_other():
    r = room("Friday open Mail", "nice weather today", "Friday stop")
    assert r.requests == ["open Mail", "stop"]


def test_other_talk_is_read_twice_at_most():
    r = room("so what did you do at the weekend with all of your friends")
    assert r.read == 2


def test_silence_is_never_read():
    r = room(30.0)
    assert r.read == 0


def test_closing_drops_what_was_heard():
    async def run():
        r = Room()
        await r.sound(0.5, 3)
        await r.speak("Friday", 1.4)
        r.w.close()
        await r.speak("open Mail")
        return r

    r = asyncio.run(run())
    assert r.requests == [] and r.events == ["listening"]


def test_a_broken_speech_model_ends_it_once():
    async def run():
        r = Room()
        r.broken = True
        await r.sound(0.5, 3)
        await r.speak("Friday open Mail")
        await r.speak("Friday open Mail")
        return r

    r = asyncio.run(run())
    assert r.failures == ["no model"] and r.w.closed and r.requests == []
