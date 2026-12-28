"""Hands-free over the wire: media kind 4 and input.audio.wake. The sentence
rule and the timing are in test_wake.py; here the speech model is a stand-in."""

import array
import asyncio

from test_server import HEADER, client, send, until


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
