"""Freefall's own voice, made on this computer: Kokoro-82M (Apache-2.0), run
by ONNX Runtime on the CPU. No key, and nothing leaves the machine.

Freefall.app starts `freefall voice` while spoken replies use this voice. It
writes one JSON object per line: {"id": 1, "text": "Hi.", "voice": "af_heart",
"speed": 1.0} to speak, {"stop": 1} to drop everything up to that id, {} to
load the model ahead of time. The sound comes back on stdout in frames: two
little-endian uint32 (id, byte count), then that much 24 kHz mono PCM16. A
count of 0 ends a line, FAILED means it could not be spoken. The process ends
when the app closes its stdin, and after a minute without a line; the app
starts it again with the next task.

Text becomes sounds with espeak-ng (the `local-voice` extra), written the way
the model was trained to read them.
"""

from __future__ import annotations

import ctypes
import importlib.metadata
import json
import os
import queue
import re
import struct
import sys
import tempfile
import threading
from pathlib import Path
from typing import BinaryIO, Iterable, Iterator

from . import local_speech

SPEC = "kokoro:82m"
RATE = 24_000
VOICES = ("af_heart", "af_bella", "bf_emma", "bf_isabella")
FAILED = 0xFFFFFFFF
MAX_TOKENS = 500  # the model reads at most 510 sounds at once
THREADS = 6  # speaks four times faster than real time on an M5
IDLE_S = 60.0  # the process ends after this long without a word: the model takes about 1 GB

# espeak-ng's notation to the model's own, longest first. From misaki
# (Apache-2.0), the front end Kokoro was trained with; "^" ties two letters.
_SOUNDS = {
    "ʔˌn\u0329": "tn", "ʔn\u0329": "tn", "ʔn": "tn", "ʔ": "t",
    "a^ɪ": "I", "a^ʊ": "W", "d^ʒ": "ʤ", "e^ɪ": "A", "e": "A", "t^ʃ": "ʧ", "ɔ^ɪ": "Y",
    "ə^l": "ᵊl", "ʲo": "jo", "ʲə": "jə", "ʲ": "", "ɚ": "əɹ", "r": "ɹ", "x": "k", "ç": "k",
    "ɐ": "ə", "ɬ": "l", "\u0303": "",
}  # fmt: skip
_BRITISH = {"e^ə": "ɛː", "iə": "ɪə", "ə^ʊ": "Q"}
_AMERICAN = {"o^ʊ": "O", "ɜːɹ": "ɜɹ", "ɜː": "ɜɹ", "ɪə": "iə", "ː": ""}


def problem(spec: str = SPEC) -> str | None:
    """Why this voice cannot speak now and what to do about it, or None."""
    if not local_speech.python_supported():
        return local_speech.UNSUPPORTED
    try:
        importlib.metadata.distribution("espeakng-loader")
    except importlib.metadata.PackageNotFoundError:
        return "Freefall's own voice is not part of this brain. In the Freefall folder, run: make app"
    if not local_speech.runtime_available():
        return local_speech.NO_RUNTIME
    if not local_speech.installed(spec):
        return f"The voice {spec} is not downloaded. Run: freefall speech-model install {spec}"
    return None


def to_model(sounds: str, british: bool) -> str:
    """espeak-ng's notation, rewritten as the sounds the model knows."""
    for a in sorted(_SOUNDS, key=len, reverse=True):
        sounds = sounds.replace(a, _SOUNDS[a])
    sounds = re.sub(r"(\S)\u0329", r"ᵊ\1", sounds).replace("\u0329", "")
    for a, b in (_BRITISH if british else _AMERICAN).items():
        sounds = sounds.replace(a, b)
    return sounds.replace("^", "").replace("ɹɹ", "ɹ")


def sentences(text: str) -> list[str]:
    """What is spoken in one breath. Sent on its own, so the first sentence
    plays while the next is made."""
    parts = re.findall(r".+?(?:[.!?…]+[\"')\]]*(?=\s|$)|$)", " ".join(text.split()))
    return [p.strip() for p in parts if re.search(r"\w", p)]


def full_precision(folder: Path) -> Path:
    """The model with 32-bit numbers, written once next to the download.

    The download keeps half-precision ones, half the size. On a CPU they
    overflow: about one sentence in eight came out silent (120 sentences, M5,
    ONNX Runtime 1.23.2), and none in full precision."""
    target = folder / "model-f32.onnx"
    if target.is_file():
        return target
    data = widen((folder / "model.onnx").read_bytes())
    fd, temp = tempfile.mkstemp(prefix="model-f32.", suffix=".part", dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(temp, target)
    except OSError:
        Path(temp).unlink(missing_ok=True)
        raise
    return target


def _onnx_model():
    """The fields of ONNX's ModelProto that `widen` changes; protobuf keeps
    the rest as it is. So the `onnx` package is not needed for one rewrite."""
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

    kinds = descriptor_pb2.FieldDescriptorProto
    file = descriptor_pb2.FileDescriptorProto(name="freefall_onnx.proto", package="freefall_onnx", syntax="proto2")
    one, many = kinds.LABEL_OPTIONAL, kinds.LABEL_REPEATED
    for name, fields in {
        "Tensor": [("data_type", 2, kinds.TYPE_INT32, one), ("int32_data", 5, kinds.TYPE_INT32, many),
                   ("raw_data", 9, kinds.TYPE_BYTES, one)],
        "Attribute": [("name", 1, kinds.TYPE_STRING, one), ("i", 3, kinds.TYPE_INT64, one), ("t", 5, "Tensor", one),
                      ("g", 6, "Graph", one), ("graphs", 11, "Graph", many)],
        "Node": [("op_type", 4, kinds.TYPE_STRING, one), ("attribute", 5, "Attribute", many)],
        "TensorType": [("elem_type", 1, kinds.TYPE_INT32, one)],
        "Type": [("tensor_type", 1, "TensorType", one)],
        "Value": [("type", 2, "Type", one)],
        "Graph": [("node", 1, "Node", many), ("initializer", 5, "Tensor", many), ("input", 11, "Value", many),
                  ("output", 12, "Value", many), ("value_info", 13, "Value", many)],
        "Model": [("graph", 7, "Graph", one)],
    }.items():  # fmt: skip
        message = file.message_type.add(name=name)
        for field, number, kind, label in fields:
            f = message.field.add(name=field, number=number, label=label)
            if isinstance(kind, str):
                f.type, f.type_name = kinds.TYPE_MESSAGE, f".freefall_onnx.{kind}"
            else:
                f.type = kind
    pool = descriptor_pool.DescriptorPool()
    pool.AddSerializedFile(file.SerializeToString())
    return message_factory.GetMessageClass(pool.FindMessageTypeByName("freefall_onnx.Model"))()


def widen(model: bytes) -> bytes:
    """An ONNX model with every 16-bit float made a 32-bit one."""
    import numpy as np

    half, full = 10, 1  # ONNX's FLOAT16 and FLOAT

    def tensor(t) -> None:
        if t.data_type == half:
            raw = t.raw_data if t.HasField("raw_data") else np.array(t.int32_data, np.uint16).tobytes()
            t.raw_data = np.frombuffer(raw, "<f2").astype("<f4").tobytes()
            t.ClearField("int32_data")
            t.data_type = full

    def graph(g) -> None:
        for t in g.initializer:
            tensor(t)
        for v in (*g.input, *g.output, *g.value_info):
            if v.type.tensor_type.elem_type == half:
                v.type.tensor_type.elem_type = full
        for node in g.node:
            for a in node.attribute:
                if a.HasField("t"):
                    tensor(a.t)
                if a.HasField("g"):
                    graph(a.g)
                for inner in a.graphs:
                    graph(inner)
                if node.op_type == "Cast" and a.name == "to" and a.i == half:
                    a.i = full

    m = _onnx_model()
    m.ParseFromString(model)
    graph(m.graph)
    return m.SerializeToString()


class Espeak:
    def __init__(self) -> None:
        import espeakng_loader

        lib = ctypes.cdll.LoadLibrary(espeakng_loader.get_library_path())
        lib.espeak_TextToPhonemes.restype = ctypes.c_char_p
        lib.espeak_TextToPhonemes.argtypes = [ctypes.POINTER(ctypes.c_char_p), ctypes.c_int, ctypes.c_int]
        if lib.espeak_Initialize(2, 0, espeakng_loader.get_data_path().encode(), 0) < 0:
            raise local_speech.LocalSpeechError("espeak-ng did not start")
        self.lib, self.language = lib, ""

    def sounds(self, text: str, british: bool) -> str:
        language = "gmw/en" if british else "en-us"
        if language != self.language:
            if self.lib.espeak_SetVoiceByName(language.encode()) != 0:
                raise local_speech.LocalSpeechError("espeak-ng has no English")
            self.language = language
        out = []
        # espeak drops punctuation, and the model needs it: it is the melody.
        for words, mark in re.findall(r"([^.,!?;:…—]*)([.,!?;:…—]*)", re.sub(r"(?<=\d)[,](?=\d{3})", "", text)):
            rest, said = ctypes.c_char_p(words.encode()), []
            while words.strip() and rest.value:
                # 1: UTF-8 in; 0x82: IPA with "^" between tied letters.
                said.append((self.lib.espeak_TextToPhonemes(ctypes.byref(rest), 1, ord("^") << 8 | 0x82) or b"").decode())
            out.append(to_model(" ".join(said).strip(), british) + mark[:1])
        return " ".join(p for p in out if p)


class Voice:
    def __init__(self) -> None:
        import numpy as np
        import onnxruntime as ort

        folder = local_speech.model_dir(SPEC)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = min(THREADS, os.cpu_count() or 1)
        opts.log_severity_level = 3
        # Memory goes back after each sentence instead of staying at its peak.
        opts.enable_cpu_mem_arena = False
        opts.enable_mem_pattern = False
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.np = np
        self.session = ort.InferenceSession(str(full_precision(folder)), opts, providers=["CPUExecutionProvider"])
        self.vocab = json.loads((folder / "tokenizer.json").read_text(encoding="utf-8"))["model"]["vocab"]
        self.styles = {v: np.fromfile(folder / f"{v}.bin", np.float32).reshape(-1, 1, 256) for v in VOICES}
        self.espeak = Espeak()

    def pcm(self, sentence: str, voice: str, speed: float) -> bytes:
        """One sentence as 24 kHz mono PCM16."""
        np = self.np
        voice = voice if voice in self.styles else VOICES[0]
        ids = [self.vocab[c] for c in self.espeak.sounds(sentence, voice[0] == "b") if c in self.vocab][:MAX_TOKENS]
        if not ids:
            return b""
        wave = self.session.run(
            None,
            {
                "input_ids": np.array([[0, *ids, 0]], np.int64),
                "style": self.styles[voice][len(ids)],
                "speed": np.array([min(2.0, max(0.5, speed))], np.float32),
            },
        )[0].reshape(-1)
        if not np.isfinite(wave).all():
            raise local_speech.LocalSpeechError("the voice made no sound")  # the Mac's voice reads it
        peak = float(np.abs(wave).max()) if len(wave) else 0.0
        if peak > 0.95:
            wave = wave * (0.95 / peak)  # a loud voice must not crackle
        return (wave * 32767).astype("<i2").tobytes()


def _lines(stdin: Iterable[str], jobs: queue.Queue, stopped: list[int]) -> None:
    """Reads ahead of the voice, so a stop is heard while a sentence is made."""
    for line in stdin:
        try:
            job = json.loads(line)
        except ValueError:
            continue
        if not isinstance(job, dict):
            continue
        if isinstance(job.get("stop"), int):
            stopped[0] = max(stopped[0], job["stop"])
        else:
            jobs.put(job)
    jobs.put(None)


def _jobs(jobs: queue.Queue, idle: float) -> Iterator[dict]:
    """Each job, until stdin closes or nothing came for `idle` seconds."""
    while True:
        try:
            job = jobs.get(timeout=idle)
        except queue.Empty:
            return
        if job is None:
            return
        yield job


def serve(stdin: Iterable[str] | None = None, out: BinaryIO | None = None, make=Voice, idle: float = IDLE_S) -> int:
    if make is Voice and (why := problem()):
        print(why, file=sys.stderr, flush=True)
        return 3
    if out is None:
        # Sound, not text: past the wrapper that scrubs keys from what is printed.
        out = os.fdopen(os.dup(1), "wb", buffering=0)
    jobs: queue.Queue = queue.Queue()
    stopped = [0]
    source = sys.stdin if stdin is None else stdin
    threading.Thread(target=_lines, args=(source, jobs, stopped), name="voice-lines", daemon=True).start()
    voice = None

    def send(job_id: int, count: int, data: bytes = b"") -> None:
        out.write(struct.pack("<II", job_id, count) + data)

    try:
        for job in _jobs(jobs, idle):
            job_id, text = job.get("id"), job.get("text")
            try:
                voice = voice or make()
                if not isinstance(job_id, int) or not isinstance(text, str):
                    continue
                for sentence in sentences(text):
                    if job_id <= stopped[0]:
                        break
                    data = voice.pcm(sentence, str(job.get("voice") or VOICES[0]), float(job.get("speed") or 1.0))
                    if data and job_id > stopped[0]:
                        send(job_id, len(data), data)
                send(job_id, 0)
            except BrokenPipeError:
                raise
            except Exception as exc:  # the app reads this line with the Mac's voice instead
                print(f"voice: {type(exc).__name__}", file=sys.stderr, flush=True)
                if isinstance(job_id, int):
                    send(job_id, FAILED)
    except BrokenPipeError:
        return 0  # the app is gone
    return 0
