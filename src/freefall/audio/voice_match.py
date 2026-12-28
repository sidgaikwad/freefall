"""Hands-free for one voice: does this sentence sound like the user?

A small speaker model (WeSpeaker CAM++, 29 MB) turns the sound of a voice into
512 numbers; two recordings of one person give numbers that point the same way.
The user reads a few sentences once (`Learner`), their average is kept in
`~/.freefall/voice.json`, and every hands-free sentence is compared with it
before anything is done with its words. All of it runs on this computer.

It is a filter, not a lock: a recording of the user, or a voice much like
theirs, passes. Nothing that needs a click is given by it.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import threading
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from . import local_speech
from .utterance import clean_transcript
from .vad import EnergyVAD

SPEC = "campplus:en"
RATE = 16_000
_FRAME, _STEP, _FFT, _BINS = 400, 160, 512, 80  # 25 ms every 10 ms, as the model was trained


def _mel_banks():
    import numpy as np

    def mel(hz):
        return 1127.0 * np.log(1.0 + hz / 700.0)

    low, high = mel(20.0), mel(RATE / 2)
    step = (high - low) / (_BINS + 1)
    left = low + step * np.arange(_BINS)[:, None]
    at = mel(np.arange(_FFT // 2) * RATE / _FFT)[None, :]
    return np.maximum(0.0, np.minimum((at - left) / step, (left + 2 * step - at) / step)).astype(np.float32)


def to_model_rate(pcm: bytes, rate: int):
    """PCM16 at `rate` as 16 kHz float samples (int16 scale)."""
    import numpy as np

    x = np.frombuffer(pcm[: len(pcm) // 2 * 2], np.int16).astype(np.float32)
    if rate == RATE or not len(x):
        return x
    if rate > RATE:  # nothing above 8 kHz may fold back into the voice
        n = np.arange(-24, 25)
        cut = 0.94 * RATE / rate
        taps = np.sinc(cut * n) * np.hamming(len(n))
        x = np.convolve(x, (taps / taps.sum()).astype(np.float32), "same")
    at = np.arange(int(len(x) * RATE / rate)) * rate / RATE
    return np.interp(at, np.arange(len(x)), x).astype(np.float32)


def spoken(sound):
    """Only the talking: a sentence comes with up to a second of silence, and
    the room is not the voice."""
    import numpy as np

    n = len(sound) // _STEP
    if n == 0:
        return sound[:0]
    level = np.sqrt((sound[: n * _STEP].reshape(n, _STEP) ** 2).mean(axis=1))
    loud = level > max(30.0, 0.06 * float(np.percentile(level, 98)))
    # A tenth of a second around it stays, so words keep their ends.
    near = np.convolve(loud, np.ones(21))[10 : 10 + n] > 0
    return sound[: n * _STEP].reshape(n, _STEP)[near].reshape(-1)


def features(sound):
    """Kaldi's log mel filterbank of 16 kHz sound (int16 scale), less its mean."""
    import numpy as np

    x = np.asarray(sound, np.float32)
    if len(x) < _FRAME:
        return np.zeros((0, _BINS), np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(x, _FRAME)[::_STEP].copy()
    frames -= frames.mean(axis=1, keepdims=True)
    frames[:, 1:] -= 0.97 * frames[:, :-1]
    frames[:, 0] *= 0.03
    frames *= np.hamming(_FRAME).astype(np.float32)
    power = np.abs(np.fft.rfft(frames, _FFT))[:, : _FFT // 2] ** 2
    out = np.log(np.maximum(power @ _mel_banks().T, np.finfo(np.float32).eps)).astype(np.float32)
    return out - out.mean(axis=0, keepdims=True)


class VoiceModel:
    def __init__(self, path: os.PathLike[str] | str) -> None:
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.log_severity_level = 3
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])

    def print_of(self, sound):
        """The voice in 16 kHz `sound`, as a vector of length 1; None: too short."""
        import numpy as np

        feats = features(sound)
        if len(feats) < 20:
            return None
        v = self.session.run(None, {self.session.get_inputs()[0].name: feats[None]})[0][0]
        norm = float(np.linalg.norm(v))
        return v / norm if norm > 0 and np.isfinite(norm) else None


# How much of a likeness is enough, by seconds of talking. A word like "yes"
# holds little of a voice, so it is judged mildly. Measured with 12 voices,
# clean and in noise, on the microphone they were learned with and another.
_SHORT_S, _LONG_S = 0.6, 1.3
_SHORT, _LONG = 0.22, 0.38
_LOWEST = 0.30  # for a voice that varies a lot, still far above strangers (about 0.15)


@dataclass(frozen=True)
class Voiceprint:
    """The user's voice: 512 numbers. No sound is kept."""

    vector: tuple[float, ...]
    enough: float = _LONG  # `_LONG`, or less when their own sentences differ more

    def bar(self, seconds: float) -> float:
        part = min(1.0, max(0.0, (seconds - _SHORT_S) / (_LONG_S - _SHORT_S)))
        return _SHORT + (self.enough - _SHORT) * part


def path() -> Path:
    return Path.home() / ".freefall" / "voice.json"


def save(p: Voiceprint) -> None:
    """Only this user may read it."""
    at = path()
    at.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    new = at.with_name(at.name + ".new")
    new.unlink(missing_ok=True)
    fd = os.open(new, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "model": SPEC, "enough": p.enough, "vector": [round(x, 6) for x in p.vector]}, f)
    os.replace(new, at)


def load() -> Voiceprint | None:
    """None: no voice was learned, or the file is not one of ours."""
    try:
        d = json.loads(path().read_text(encoding="utf-8"))
        vector = tuple(float(x) for x in d["vector"])
        enough = float(d["enough"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    length = sum(x * x for x in vector)
    if d.get("model") != SPEC or len(vector) != 512 or not 0.9 < length < 1.1 or not _LOWEST <= enough <= _LONG:
        return None
    return Voiceprint(vector, enough)


def forget() -> None:
    path().unlink(missing_ok=True)


def available() -> bool:
    """The model is on this computer and can run."""
    return local_speech.problem(SPEC) is None


_model: VoiceModel | None = None
_lock = threading.Lock()


def _the_model() -> VoiceModel:
    global _model
    if _model is None:
        if why := local_speech.problem(SPEC):
            raise local_speech.LocalSpeechError(why)
        _model = VoiceModel(local_speech.model_dir(SPEC) / "model.onnx")
    return _model


def likeness(pcm: bytes, rate: int, p: Voiceprint) -> tuple[float, float]:
    """How much `pcm` sounds like `p` (1: the same), and how much is enough."""
    import numpy as np

    sound = spoken(to_model_rate(pcm, rate))
    with _lock:
        v = _the_model().print_of(sound)
    bar = p.bar(len(sound) / RATE)
    return (0.0 if v is None else float(np.dot(v, np.array(p.vector, np.float32)))), bar


def _surroundings(sound):
    """The same sentence as it may sound another day: with noise, across a
    room, and both. Without these a fan or another microphone makes the user a
    stranger."""
    import numpy as np

    rng = np.random.default_rng(len(sound))

    def noisy(x, db):
        return x + rng.normal(0, float(np.sqrt((x**2).mean())) / 10 ** (db / 20), len(x)).astype(np.float32)

    dull = np.hanning(9)[1:-1]
    far = np.convolve(sound, (dull / dull.sum()).astype(np.float32), "same")
    room = far.copy()
    for delay, gain in ((560, 0.3), (1500, 0.22), (2900, 0.1)):
        if delay < len(far):
            room[delay:] += gain * far[:-delay]
    return [sound, noisy(sound, 15), room, noisy(room, 18)]


def learn(sentences: list) -> tuple[Voiceprint | None, int]:
    """The voice in these sentences (16 kHz). None and the one that does not
    sound like the others: somebody else, or something else, was heard."""
    import numpy as np

    with _lock:
        prints = [[_the_model().print_of(x) for x in _surroundings(s)] for s in sentences]

    def middle(rows):
        v = np.mean([p for row in rows for p in row], axis=0)
        return v / np.linalg.norm(v)

    alike = [float(middle(prints[:i] + prints[i + 1 :]) @ row[0]) for i, row in enumerate(prints)]
    worst = int(np.argmin(alike))
    if alike[worst] < _LOWEST:
        return None, worst
    enough = min(_LONG, max(_LOWEST, 0.6 * float(np.median(alike))))
    return Voiceprint(tuple(float(x) for x in middle(prints)), enough), -1


# Read out loud once. Different sounds, and the kind of thing said to Friday.
SENTENCES = (
    "Friday, open my mail and read me the newest message.",
    "What is the weather going to be like this weekend?",
    "Please find a good place to eat near the office.",
    "Remind me to call my friend at half past six.",
    "Friday, play some quiet music while I finish this work.",
)


def reads(said: str, line: str) -> bool:
    """Most of the words of `line`: not the television, and not a cough."""

    def words(text):
        return re.findall(r"[a-z']+", text.lower())

    left = words(said)
    hits = 0
    for w in words(line):
        if w in left:
            left.remove(w)
            hits += 1
    return hits >= 0.6 * len(words(line))


class Learner:
    """The user reads SENTENCES to the open microphone.

    show(state, **data)  "read": the line to read, its number and how many;
                         `again` says why the last try did not count.
                         "done": learned and kept. "failed": it cannot be.
    """

    PAUSE_MS = 900
    MIN_S = 1.0
    MIN_LEVEL = 200.0  # quieter than this is somebody far away
    GIVE_UP_S = 120  # the microphone does not stay open for a lesson nobody takes

    def __init__(self, transcribe: Callable[[bytes], Awaitable[str]], show: Callable[..., Awaitable[None]], rate=24000):
        self._transcribe, self._show, self.rate = transcribe, show, rate
        self.vad = EnergyVAD(rate=rate, hangover_ms=self.PAUSE_MS, max_utterance_s=20.0)
        self.closed = False
        self._read: dict[int, object] = {}
        self._worker: asyncio.Task | None = None
        self._waited = 0  # samples since the line on screen was shown

    @property
    def at(self) -> int:
        return next((i for i in range(len(SENTENCES)) if i not in self._read), len(SENTENCES))

    async def start(self) -> None:
        await self._next()

    async def _next(self, again: str = "") -> None:
        extra = {"again": again} if again else {}
        self._waited = 0
        await self._show("read", text=SENTENCES[self.at], n=self.at + 1, of=len(SENTENCES), **extra)

    def feed(self, pcm: bytes) -> None:
        if self.closed or (self._worker is not None and not self._worker.done()):
            return  # what is said while the last line is checked is not a reading
        self._waited += len(pcm) // 2
        if self._waited > self.GIVE_UP_S * self.rate:
            self.close()
            self._worker = asyncio.get_running_loop().create_task(
                self._show("failed", again="Stopped: nothing was read for two minutes.")
            )
            return
        step = self.rate // 25 * 2
        for i in range(0, len(pcm), step):
            for event in self.vad.feed(pcm[i : i + step], emit_speech=False):
                if event.kind == "end":
                    self._worker = asyncio.get_running_loop().create_task(self._heard(event.pcm))
                    return

    def close(self) -> None:
        self.closed = True
        self._read.clear()
        if self._worker is not None and self._worker is not asyncio.current_task():
            self._worker.cancel()

    async def _heard(self, pcm: bytes) -> None:
        try:
            await self._take(pcm)
        except Exception as exc:
            self.close()
            await self._show("failed", error=exc)

    async def _take(self, pcm: bytes) -> None:
        import numpy as np

        sound = spoken(to_model_rate(pcm, self.rate))
        if len(sound) < self.MIN_S * RATE:
            return  # a cough or a chair
        if float(np.sqrt((sound**2).mean())) < self.MIN_LEVEL:
            return await self._next("Too quiet. Come closer to the microphone.")
        said = clean_transcript(await self._transcribe(pcm))
        if self.closed:
            return
        if not reads(said, SENTENCES[self.at]):
            return await self._next("I heard something else. Read the line again.")
        self._read[self.at] = sound
        if self.at < len(SENTENCES):
            return await self._next()
        found, odd = await asyncio.to_thread(learn, [self._read[i] for i in range(len(SENTENCES))])
        if self.closed:
            return
        if found is None:
            del self._read[odd]
            return await self._next("That one sounded different from the others. Read it again.")
        save(found)
        self.close()
        await self._show("done")
