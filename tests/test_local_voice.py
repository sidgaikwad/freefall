"""Freefall's own voice (audio/local_voice.py): what it is asked over stdin and
the sound it answers with. The model itself never loads here."""

import io
import json
import struct
import threading

import pytest

from freefall.audio import local_speech, local_voice


class FakeVoice:
    def __init__(self):
        self.said = []

    def pcm(self, sentence, voice, speed):
        self.said.append((sentence, voice, speed))
        if "crash" in sentence:
            raise RuntimeError("no")
        return sentence.encode()


def run(*jobs, make=None, idle=5.0):
    out = io.BytesIO()
    lines = [j if isinstance(j, str) else json.dumps(j) for j in jobs]
    assert local_voice.serve(lines, out, make or FakeVoice, idle) == 0
    data, frames = out.getvalue(), []
    while data:
        job, count = struct.unpack("<II", data[:8])
        size = 0 if count == local_voice.FAILED else count
        frames.append((job, "failed" if count == local_voice.FAILED else data[8 : 8 + size].decode()))
        data = data[8 + size :]
    return frames


def test_each_sentence_is_sent_as_soon_as_it_is_made():
    assert run({"id": 1, "text": "Your Mac is fine. Memory is at 7.5 percent!"}) == [
        (1, "Your Mac is fine."),
        (1, "Memory is at 7.5 percent!"),
        (1, ""),
    ]


def test_voice_and_speed_reach_the_model():
    voice = FakeVoice()
    run({}, {"id": 1, "text": "Hi.", "voice": "bf_emma", "speed": 1.5}, {"id": 2, "text": "Hi."}, make=lambda: voice)
    assert voice.said == [("Hi.", "bf_emma", 1.5), ("Hi.", "af_heart", 1.0)]


def test_a_line_that_fails_is_told_and_the_next_one_still_speaks():
    assert run({"id": 1, "text": "crash"}, {"id": 2, "text": "Hi."}) == [(1, "failed"), (2, "Hi."), (2, "")]


def test_lines_it_cannot_read_are_skipped():
    assert run("not json", "[1]", {"text": "no id"}, {"id": 3}, {"id": 4, "text": " ... "}) == [(4, "")]


def test_a_stop_ends_the_line_being_made():
    first, stop_read = threading.Event(), threading.Event()

    class Slow(FakeVoice):
        def pcm(self, sentence, voice, speed):
            first.set()
            assert stop_read.wait(5)
            return super().pcm(sentence, voice, speed)

    def lines():
        yield json.dumps({"id": 1, "text": "One. Two. Three."})
        assert first.wait(5)
        yield json.dumps({"stop": 1})
        yield json.dumps({"id": 2, "text": "Next."})
        stop_read.set()
        done.wait(5)

    done = threading.Event()

    class Out(io.BytesIO):
        def write(self, data):
            super().write(data)
            if data == struct.pack("<II", 2, 0):
                done.set()

    out = Out()
    assert local_voice.serve(lines(), out, Slow, 5.0) == 0
    assert out.getvalue() == struct.pack("<II", 1, 0) + struct.pack("<II", 2, 5) + b"Next." + struct.pack("<II", 2, 0)


def test_the_process_ends_when_nobody_talks():
    end = threading.Event()

    def lines():
        yield json.dumps({"id": 1, "text": "Hi."})
        end.wait(10)  # the app is still there, and silent

    out = io.BytesIO()
    assert local_voice.serve(lines(), out, FakeVoice, 0.05) == 0
    end.set()
    assert out.getvalue().endswith(b"Hi." + struct.pack("<II", 1, 0))


@pytest.mark.parametrize(
    "text, parts",
    [
        ("One. Two? Three!", ["One.", "Two?", "Three!"]),
        ("Version 2.5 is out", ["Version 2.5 is out"]),
        ('He said "go." Then left.', ['He said "go."', "Then left."]),
        ("  \n ", []),
        ("...", []),
    ],
)
def test_sentences(text, parts):
    assert local_voice.sentences(text) == parts


@pytest.mark.parametrize(
    "espeak, british, model",
    [
        ("fɹˈa^ɪde^ɪ", False, "fɹˈIdA"),
        ("mˈɛmɚɹi", False, "mˈɛməɹi"),
        ("ɡˈo^ʊ", False, "ɡˈO"),
        ("ɡˈə^ʊ", True, "ɡˈQ"),
        ("wˈɜːk", False, "wˈɜɹk"),
        ("wˈɜːk", True, "wˈɜːk"),
        ("d^ʒˈʌd^ʒ", False, "ʤˈʌʤ"),
    ],
)
def test_sounds_are_written_the_way_the_model_reads_them(espeak, british, model):
    assert local_voice.to_model(espeak, british) == model


def test_half_precision_numbers_become_full_ones(tmp_path):
    np = pytest.importorskip("numpy")
    pytest.importorskip("google.protobuf")
    m = local_voice._onnx_model()
    weights = np.array([0.5, -2.0, 65504.0], np.float32)
    m.graph.initializer.add(data_type=10, raw_data=weights.astype("<f2").tobytes())
    m.graph.initializer.add(data_type=10, int32_data=[int(np.float16(1.5).view(np.uint16))])
    m.graph.initializer.add(data_type=7, raw_data=b"12345678")  # int64: untouched
    m.graph.value_info.add().type.tensor_type.elem_type = 10
    m.graph.node.add(op_type="Cast").attribute.add(name="to", i=10)
    m.graph.node.add(op_type="Loop").attribute.add(name="body").g.initializer.add(data_type=10, raw_data=b"\0\0")
    unknown = b"\x08\x07"  # ir_version, a field the rewrite does not know
    (tmp_path / "model.onnx").write_bytes(unknown + m.SerializeToString())
    path = local_voice.full_precision(tmp_path)
    got = local_voice._onnx_model()
    got.ParseFromString(path.read_bytes())
    a, b, c = got.graph.initializer
    assert (a.data_type, b.data_type, c.data_type) == (1, 1, 7)
    assert np.frombuffer(a.raw_data, "<f4").tolist() == weights.tolist()
    assert np.frombuffer(b.raw_data, "<f4").tolist() == [1.5] and not b.int32_data
    assert c.raw_data == b"12345678"
    assert got.graph.value_info[0].type.tensor_type.elem_type == 1
    assert got.graph.node[0].attribute[0].i == 1
    assert got.graph.node[1].attribute[0].g.initializer[0].data_type == 1
    assert unknown in path.read_bytes()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["model-f32.onnx", "model.onnx"]
    path.write_bytes(b"kept")
    assert local_voice.full_precision(tmp_path).read_bytes() == b"kept", "written once"


def test_a_voice_is_never_offered_as_speech_to_text(monkeypatch, tmp_path):
    monkeypatch.setenv("FREEFALL_MODELS_DIR", str(tmp_path))
    assert not local_speech.is_local(local_voice.SPEC)
    assert not local_speech.installed(local_voice.SPEC)
    folder = local_speech.model_dir(local_voice.SPEC)
    folder.mkdir()
    for name, (_, size, _) in local_speech.entry(local_voice.SPEC).files.items():
        with (folder / name).open("wb") as f:
            f.truncate(size)
    assert local_speech.installed(local_voice.SPEC)
    assert local_speech.downloaded() is None
    assert {f"{v}.bin" for v in local_voice.VOICES} < {p.name for p in folder.iterdir()}


def test_without_the_model_the_process_says_so_and_ends(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FREEFALL_MODELS_DIR", str(tmp_path))
    assert local_voice.serve([], io.BytesIO()) == 3
    assert capsys.readouterr().err.strip()
