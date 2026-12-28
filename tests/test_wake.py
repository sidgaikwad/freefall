"""Hands-free: "Friday, open GitHub" from an open microphone. No model and
no microphone: a stand-in for the speech model knows which words each made-up
sound stands for, and writes down as many of them as were said so far."""

import array
import asyncio

import pytest

from freefall.audio.wake import Heard, WakeListener, cut_in, goes_on, parse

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
        ("Hey Friday, open GitHub", "open GitHub"),
        ("Hello Friday can you open YouTube?", "can you open YouTube?"),
        ("Hello, Friday, is it going to rain?", "is it going to rain?"),
        ("Good morning Friday, I'm looking for my notes", "I'm looking for my notes"),
        ("Okay Friday, open Chrome.", "open Chrome."),
        ("Yeah, what's up Friday, open Mail", "open Mail"),
        ("He left. Hey Friday, open Mail", "open Mail"),
        ("Hello Friday", ""),
        ("Yo, what's up Friday?", ""),
        ("Are you there, Friday?", ""),
        # As Parakeet wrote "hello Friday" and "what's up Friday" down.
        ("Low Friday?", ""),
        ("Joe, what's up Friday?", ""),
        ("Ya what's your Pee Friday?", ""),
        ("Hello Friday, yeah, what what's a Friday", ""),
        ("Friday! Hey Friday, open Mail", "open Mail"),
        ("Friday, open Mail. Friday, open Notes", "open Mail. Friday, open Notes"),
        ("What what's a Friday", ""),
        ("Fryday, open Mail", "open Mail"),
        ("Hey Fri-day, open Mail", "open Mail"),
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
        "Hey, Friday is fine for me",
        "Hey Friday is fine for me",
        "Okay, Friday works",
        "Hello, Friday, at five",
        "What's up Friday night?",
        "What's on Friday?",
        "What's your plan Friday?",
        "What a Friday!",
        "See you Friday",
        "Are we free Friday?",
        "Happy Friday",
        "I said hello Friday",
        "Say hello to Friday",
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
        self.turn, self.cuts = "", []
        self.w = WakeListener(
            self.transcribe, self.say, self.request, self.failed, rate=RATE, turn=lambda: self.turn, cut=self.cut
        )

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

    async def request(self, text, cuts):
        self.requests.append(text)
        self.cuts.append(cuts)
        if cuts:
            self.turn = "stopped" if text == "stop" else "runs"

    async def cut(self):
        self.events.append("cut")
        self.turn = "stopped"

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


def room(*said, turn=""):
    async def run():
        r = Room()
        r.turn = turn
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


@pytest.mark.parametrize(
    "text, request_",
    [
        ("No, that's wrong, open the second one.", "No, that's wrong, open the second one."),
        ("Abort, this is wrong, do the right thing", "Abort, this is wrong, do the right thing"),
        ("Not that one, the other one", "Not that one, the other one"),
        ("No, the second one", "No, the second one"),
        ("No, not Chrome, Safari", "No, not Chrome, Safari"),
        ("I said open YouTube", "I said open YouTube"),
        ("Open YouTube instead", "Open YouTube instead"),
        ("No, that's wrong.", ""),
        ("This is not what I asked for", ""),
        ("Stop.", "stop"),
        ("Wait", "stop"),
        ("Hold on", "stop"),
        ("No no no", "stop"),
    ],
)
def test_cutting_in_on_a_task_needs_no_name(text, request_):
    heard = cut_in(text, "runs")
    assert heard is not None and heard.cuts and heard.request == request_
    assert parse(text) is None, "with no task it is other talk"


@pytest.mark.parametrize(
    "text",
    [
        "No",
        "No, I'm not coming tonight",
        "No, there will be no meeting on Friday",
        "I said one command and it did that thing",
        "Wait, what did he say?",
        "Wait, do you want coffee?",
        "Stop talking about it",
        "Not this week",
        "Let's go to the beach instead",
        "Open the window please",
        "Now open the first one",  # only after a task
        "So what did you do at the weekend",
    ],
)
def test_other_talk_does_not_cut_in(text):
    assert cut_in(text, "runs") is None


def test_after_a_task_what_comes_next_needs_no_name():
    assert cut_in("Now open the first one", "done") == Heard("Now open the first one", cuts=True)
    assert cut_in("Open the first one", "stopped") == Heard("Open the first one", cuts=True)
    assert cut_in("Open the first one", "done") is None
    assert cut_in("Stop", "done") is None


def test_the_wrong_thing_stops_before_the_sentence_is_over():
    async def run():
        r = Room()
        r.turn = "runs"
        await r.sound(0.5, 3)
        await r.speak("no that's wrong open the second one from the top of the list", pause=0)
        early = list(r.events)
        await r.sound(1.4, 3)
        return early, r

    early, r = asyncio.run(run())
    assert early == ["cut", "listening"]
    assert r.requests == ["no that's wrong open the second one from the top of the list"] and r.cuts == [True]


def test_what_to_do_instead_may_come_after_a_pause():
    r = room(("no that's wrong", 2.0), "open the second one", turn="runs")
    assert r.requests == ["open the second one"] and r.cuts == [True]
    assert r.events[:2] == ["cut", "listening"]


def test_a_no_and_then_the_right_thing():
    r = room(("no", 0.8), "the second one", turn="runs")
    assert r.requests == ["no the second one"] and r.cuts == [True]
    assert room(("no", 0.8), "I am not hungry", turn="runs").events == []


def test_the_name_and_a_correction():
    r = room("Friday that's wrong open YouTube", turn="runs")
    assert r.requests == ["that's wrong open YouTube"] and r.cuts == [True]
    r = room("Friday open Mail", turn="runs")
    assert r.requests == ["open Mail"] and r.cuts == [False], "a new request waits its turn"


def test_a_stop_and_then_the_right_thing():
    r = room("stop", "open the second one", turn="runs")
    assert r.requests == ["stop", "open the second one"] and r.cuts == [True, True]
