"""Hands-free over the wire: media kind 4 and input.audio.wake. The sentence
rule and the timing are in test_wake.py; here the speech model is a stand-in."""

import array
import asyncio
import itertools

from freefall.providers.fake import FakeProvider
from test_server import HEADER, ack, client, frame, send, until


class Said:
    name = "fake:said"
    text = "Friday, show me a dry run"

    async def transcribe(self, pcm, rate):
        return self.text


RATE = 24000


def tone(seconds, level=6000):
    return array.array("h", [level, -level] * int(RATE * seconds / 2)).tobytes()


def local(monkeypatch, stays=True):
    monkeypatch.setattr("freefall.server.session.make_stt", lambda *a, **kw: Said())
    monkeypatch.setattr("freefall.server.session.voice_stays_local", lambda cfg: stays)


def test_a_sentence_from_the_open_microphone_starts_a_task(monkeypatch):
    local(monkeypatch)

    async def run():
        async with client() as (ws, s):
            s.capabilities.add("audio.wake")
            await send(ws, "input.audio.wake", on=True)
            await ws.send(HEADER.pack(4, 0, 1) + tone(1.0) + tone(1.5, 2))
            assert (await until(ws, "wake.heard", state="request"))["text"] == "show me a dry run"
            await until(ws, "task.updated", title="show me a dry run")
            assert not s.audio, "it never mixes with push to talk's recording"

    asyncio.run(run())


def test_sound_is_dropped_while_it_is_off(monkeypatch):
    local(monkeypatch)

    async def run():
        async with client() as (ws, s):
            s.capabilities.add("audio.wake")
            await ws.send(HEADER.pack(4, 0, 1) + tone(1.0) + tone(1.5, 2))
            await send(ws, "input.audio.wake", on=True)
            await send(ws, "input.audio.wake", on=False)
            await ws.send(HEADER.pack(4, 0, 2) + tone(1.0) + tone(1.5, 2))
            await asyncio.sleep(0.1)
            assert s.wake is None and s.transcription is None and not s.audio

    asyncio.run(run())


def test_it_is_refused_when_speech_goes_to_a_company(monkeypatch):
    local(monkeypatch, stays=False)

    async def run():
        async with client() as (ws, s):
            s.capabilities.add("audio.wake")
            await send(ws, "input.audio.wake", on=True)
            assert (await until(ws, "error"))["code"] == "wake"
            assert s.wake is None

    asyncio.run(run())


class Planner(FakeProvider):
    """Never finishes a task by itself; keeps what it was told."""

    def __init__(self):
        super().__init__()
        self.told = []
        self.finish = False

    async def stream(self, messages, *a, **kw):
        self.told.append("\n".join(str(m.content) for m in messages))
        if self.finish:
            yield 'done "ok"'
        else:
            await asyncio.sleep(60)


async def pictures(ws):
    """The app keeps sending the screen; a task after a stop waits for a new one."""
    for seq in itertools.count(18):
        await ws.send(frame(seq=seq))
        await send(ws, "media.frame.meta", seq=seq, display=7)
        await asyncio.sleep(0.05)


def cutting_in(monkeypatch, steps):
    local(monkeypatch)
    planner = Planner()
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *_: planner)

    async def run():
        async with client() as (ws, s):
            s.capabilities.add("audio.wake")
            await send(ws, "input.audio.wake", on=True)
            screen = asyncio.create_task(pictures(ws))
            try:
                await steps(ws, s, planner)
            finally:
                screen.cancel()

    asyncio.run(run())


async def told(planner, n):
    async with asyncio.timeout(3):
        while len(planner.told) < n:
            await asyncio.sleep(0.01)
    return planner.told[n - 1]


def titles(s):
    return [(t.title, s.task_state(t)) for t in s.tasks.list()]


def test_a_correction_stops_the_task_and_goes_on_from_it(monkeypatch):
    async def steps(ws, s, planner):
        await s.start("find gaming channels on YouTube", user=True)
        await told(planner, 1)
        first = s.current
        assert s.cut_turn() == "runs"
        await s.heard("No, that's wrong, open the second one", cuts=True)
        now = await told(planner, 2)
        assert first in s.stopped and s.current != first
        assert "No, that's wrong, open the second one (about: find gaming channels on YouTube)" in now
        assert "The user cut in" in now
        await s.heard("No, the third one", cuts=True)
        again = await told(planner, 3)
        assert "No, the third one (about: find gaming channels on YouTube / No, that's wrong, open the" in again

    cutting_in(monkeypatch, steps)


def test_requests_that_waited_still_follow_a_correction_but_not_a_stop(monkeypatch):
    async def steps(ws, s, planner):
        await s.start("find gaming channels", user=True)
        await told(planner, 1)
        await s.heard("show me my mail")
        await s.heard("No, search for cooking channels", cuts=True)
        await told(planner, 2)
        assert s.planning_busy() and [e[0] for e in s.list[1]][0] == s.current
        assert titles(s)[-1] == ("show me my mail", "queued")
        await s.heard("stop", cuts=True)
        assert not s.planning_busy() and s.cut_rest == [] and s.cut_turn() == "stopped"
        assert not [t for t in s.tasks.list() if t.status != "done"]

    cutting_in(monkeypatch, steps)


def test_the_next_request_after_a_task_knows_it(monkeypatch):
    async def steps(ws, s, planner):
        planner.finish = True
        await s.start("find gaming channels", user=True)
        await ack(ws, (await until(ws, "computer.commands"))["cmds"][0])
        await asyncio.wait_for(s.job, 3)
        assert s.cut_turn() == "done"
        planner.finish = False
        n = len(planner.told)
        await s.heard("Now open the first one", cuts=True)
        assert "Now open the first one (about: find gaming channels)" in await told(planner, n + 1)

    cutting_in(monkeypatch, steps)


def test_a_task_of_another_program_is_stopped_and_not_quoted(monkeypatch):
    async def steps(ws, s, planner):
        await s.start("a task from another program")
        await told(planner, 1)
        await s.heard("No, open Mail", cuts=True)
        assert "about:" not in s.tasks.get(s.current).title
        assert "Task: No, open Mail" in (await told(planner, 2))

    cutting_in(monkeypatch, steps)


def test_a_sentence_from_the_open_microphone_cuts_in(monkeypatch):
    async def steps(ws, s, planner):
        await s.start("find gaming channels", user=True)
        await told(planner, 1)
        monkeypatch.setattr(Said, "text", "No, that's wrong, open the second one")
        await ws.send(HEADER.pack(4, 0, 1) + tone(1.0) + tone(1.5, 2))
        heard = await until(ws, "wake.heard", state="request")
        assert heard["text"] == "No, that's wrong, open the second one"
        assert "(about: find gaming channels)" in await told(planner, 2)

    cutting_in(monkeypatch, steps)


def test_a_follow_up_sees_the_list_the_task_before_it_answered_with(monkeypatch):
    async def steps(ws, s, planner):
        s.memory = "The user likes short answers."
        t = s.tasks.add("list the trending repositories")
        s.remember(t, "listed; the answer it showed: " + "owner/repository, " * 60 + "last/one")
        await s.start("take that list to a new session", user=True)
        assert "last/one" in await told(planner, 1)
        s.remember(t, "done")
        assert len(s._history[0][3]) == 400, "only the newest stays long"

    cutting_in(monkeypatch, steps)
