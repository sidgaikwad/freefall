"""Hands-free for one voice (audio/voice_match.py). No model and no microphone:
a stand-in tells "voices" apart by their pitch."""

import array
import asyncio
import json
import math
import stat
import sys

import pytest

pytest.importorskip("numpy")
import numpy as np

from freefall.audio import local_speech, voice_match
from freefall.audio.voice_match import SENTENCES, Learner, Voiceprint

RATE = 24000


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(voice_match, "path", lambda: tmp_path / ".freefall" / "voice.json")
    monkeypatch.setattr(voice_match, "_model", ByPitch())
    return tmp_path


def person(hz, seconds=2.0, rate=RATE, level=6000):
    at = np.arange(int(seconds * rate)) / rate
    return (level * np.sin(2 * math.pi * hz * at)).astype(np.int16).tobytes()


def quiet(seconds):
    return array.array("h", [2, -2] * int(RATE * seconds / 2)).tobytes()


class ByPitch:
    """512 numbers that point the same way for sounds of one pitch."""

    def print_of(self, sound):
        if len(sound) < 400:
            return None
        crossings = int(np.count_nonzero(np.diff(np.signbit(sound[: len(sound) // 2]))))
        v = np.zeros(512, np.float32)
        v[min(511, round(crossings / (len(sound) // 2) * voice_match.RATE / 200))] = 1.0
        return v


def voice(hz):
    return Voiceprint(tuple(float(x) for x in ByPitch().print_of(voice_match.to_model_rate(person(hz), RATE))))


def test_the_learned_voice_is_told_from_another():
    me = voice(300)
    like, enough = voice_match.likeness(person(300) + quiet(1), RATE, me)
    assert like >= enough
    like, enough = voice_match.likeness(person(900) + quiet(1), RATE, me)
    assert like < enough


@pytest.mark.parametrize("pcm", [b"", b"\0", quiet(0.01), quiet(2.0)[:300]])
def test_no_voice_is_nobodys(pcm):
    like, enough = voice_match.likeness(pcm, RATE, voice(300))
    assert like < enough


def test_a_short_word_is_judged_mildly_and_a_sentence_is_not():
    me = Voiceprint((1.0,) + (0.0,) * 511)
    assert me.bar(0.4) < me.bar(1.0) < me.bar(1.5) == me.bar(9.0) == me.enough


def test_silence_around_the_words_does_not_count():
    sound = voice_match.to_model_rate(quiet(1) + person(300, 1.0) + quiet(2), RATE)
    assert 0.9 < len(voice_match.spoken(sound)) / voice_match.RATE < 1.4


def test_what_is_kept_is_small_private_and_not_sound(home):
    voice_match.save(voice(300))
    at = voice_match.path()
    if sys.platform != "win32":
        assert stat.S_IMODE(at.stat().st_mode) == 0o600
    assert set(json.loads(at.read_text())) == {"version", "model", "enough", "vector"}
    assert at.stat().st_size < 20_000
    assert voice_match.load().vector == pytest.approx(voice(300).vector)
    assert [p.name for p in at.parent.iterdir()] == ["voice.json"]
    voice_match.forget()
    assert voice_match.load() is None and not at.exists()
    voice_match.forget()  # twice is fine


@pytest.mark.parametrize(
    "change",
    [
        {"vector": [0.0] * 512},
        {"vector": [1.0]},
        {"vector": "me"},
        {"model": "another"},
        {"enough": -1.0},  # everybody would pass
        {"enough": 0.0},
        {"enough": None},
        {"vector": [float("nan")] * 512},
    ],
)
def test_a_changed_file_is_no_voice(change):
    voice_match.save(voice(300))
    kept = json.loads(voice_match.path().read_text())
    voice_match.path().write_text(json.dumps({**kept, **change}))
    assert voice_match.load() is None


@pytest.mark.parametrize("text", ["", "[]", "null", "{", '"x"'])
def test_a_broken_file_is_no_voice(text):
    voice_match.path().parent.mkdir()
    voice_match.path().write_text(text)
    assert voice_match.load() is None


def test_the_model_is_not_offered_as_speech_to_text():
    assert not local_speech.is_local(voice_match.SPEC)
    assert voice_match.SPEC not in local_speech.VOICES
    m = local_speech.entry(voice_match.SPEC)
    assert m.revision and all(len(sha) == 64 for _, _, sha in m.files.values())


# Learning.


class Reader:
    """Reads the lines out: (pitch, words) for each try."""

    def __init__(self, monkeypatch=None):
        self.shown, self.words = [], ""
        self.learner = Learner(self.transcribe, self.show, RATE)

    async def transcribe(self, pcm):
        return self.words

    async def show(self, state, **data):
        self.shown.append((state, data))

    async def read(self, words=None, hz=300, level=6000, seconds=2.0):
        self.words = SENTENCES[self.learner.at] if words is None else words
        self.learner.feed(person(hz, seconds, level=level) + quiet(1.2))
        while self.learner._worker is not None and not self.learner._worker.done():
            await asyncio.sleep(0.005)


def test_five_lines_teach_the_voice():
    async def run():
        r = Reader()
        await r.learner.start()
        assert r.shown == [("read", {"text": SENTENCES[0], "n": 1, "of": 5})]
        for _ in SENTENCES:
            assert voice_match.load() is None, "nothing is kept before the last line"
            await r.read()
        assert [s for s, _ in r.shown] == ["read"] * 5 + ["done"]
        assert r.learner.closed and not r.learner._read, "the sound is gone"

    asyncio.run(run())
    me = voice_match.load()
    like, enough = voice_match.likeness(person(300), RATE, me)
    assert like >= enough
    like, enough = voice_match.likeness(person(900), RATE, me)
    assert like < enough / 2


@pytest.mark.parametrize(
    "bad", [{"words": "And now the weather for the north of the country"}, {"words": ""}, {"level": 150}]
)
def test_the_television_or_a_whisper_is_not_a_reading(bad):
    async def run():
        r = Reader()
        await r.learner.start()
        await r.read(**bad)
        state, data = r.shown[-1]
        assert state == "read" and data["n"] == 1
        assert "again" in data or bad.get("level"), "quieter than the room opens nothing"
        await r.read()
        assert r.shown[-1][1] == {"text": SENTENCES[1], "n": 2, "of": 5}

    asyncio.run(run())


def test_a_line_read_by_somebody_else_is_asked_for_again():
    async def run():
        r = Reader()
        await r.learner.start()
        for i in range(5):
            await r.read(hz=900 if i == 2 else 300)
        state, data = r.shown[-1]
        assert (state, data["n"], data["text"]) == ("read", 3, SENTENCES[2]) and "different" in data["again"]
        assert voice_match.load() is None
        await r.read()
        assert r.shown[-1][0] == "done"

    asyncio.run(run())


def test_leaving_keeps_the_voice_known_before():
    voice_match.save(voice(300))

    async def run():
        r = Reader()
        await r.learner.start()
        await r.read(hz=900)
        r.learner.close()
        r.learner.feed(person(900) + quiet(1.2))
        assert not r.learner._read

    asyncio.run(run())
    assert voice_match.load().vector == pytest.approx(voice(300).vector)


def test_a_lesson_nobody_takes_ends():
    async def run():
        r = Reader()
        await r.learner.start()
        for _ in range(Learner.GIVE_UP_S // 10 + 1):
            r.learner.feed(quiet(10))
        await asyncio.sleep(0.01)
        assert r.shown[-1][0] == "failed" and r.learner.closed

    asyncio.run(run())


def test_a_speech_model_that_fails_ends_the_lesson():
    async def run():
        r = Reader()

        async def broken(pcm):
            raise RuntimeError("gone")

        r.learner._transcribe = broken
        await r.learner.start()
        await r.read()
        assert r.shown[-1][0] == "failed" and r.learner.closed

    asyncio.run(run())


@pytest.mark.parametrize(
    "said, counts",
    [
        ("Remind me to call my friend at half past six.", True),
        ("remind me to call my friend at 6.30", True),
        ("Remind me to go", False),
        ("", False),
        ("half half half half half half half half", False),
    ],
)
def test_most_of_the_words_must_be_there(said, counts):
    assert voice_match.reads(said, SENTENCES[3]) is counts
