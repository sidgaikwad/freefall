import Foundation
import Testing
@testable import FreefallClient
@testable import FreefallCore

/// Freefall's own voice: the helper process it asks, the sound it answers
/// with, and the Mac's voice when it cannot. No model and no sound here: a
/// shell script plays the helper.
@Suite struct OwnVoiceTests {
    final class Sink: PCMSink, @unchecked Sendable {
        let lock = NSLock()
        var data = Data()
        var bytes: Data { lock.withLock { data } }
        func play(_ pcm: Data) { lock.withLock { data.append(pcm) } }
        func flush() {}
    }

    static func frame(_ id: UInt32, _ count: UInt32, _ pcm: String = "") -> Data {
        var d = Data()
        for n in [id, count] { withUnsafeBytes(of: n.littleEndian) { d.append(contentsOf: $0) } }
        return d + Data(pcm.utf8)
    }

    func helper(_ script: String) -> VoiceHelper {
        VoiceHelper(command: { BrainLaunch.Command(executable: "/bin/sh", arguments: ["-c", script]) })
    }

    func wait(_ until: () -> Bool) async -> Bool {
        for _ in 0..<400 {
            if until() { return true }
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
        return until()
    }

    @Test func framesAreReadWhereverTheyAreCut() {
        let all = Self.frame(1, 4, "abcd") + Self.frame(1, 0) + Self.frame(2, .max)
        var buffer = Data(), got: [VoiceHelper.Frame] = []
        for byte in all {
            buffer.append(byte)
            got += VoiceHelper.frames(&buffer)
        }
        #expect(got == [.init(id: 1, pcm: Data("abcd".utf8)), .init(id: 1, end: true), .init(id: 2, end: true, failed: true)])
        #expect(buffer.isEmpty)
    }

    /// One line in, its sound out; the microphone is deaf meanwhile.
    @Test func aLineIsPlayed() async {
        let sink = Sink(), fake = FakeSpeech()
        // Reads the warm-up line and the line to speak, then answers line 1.
        let v = OwnVoice(voice: "bf_emma", sink: sink, fallback: fake,
                         helper: helper(#"read a; read b; printf '\001\000\000\000\004\000\000\000abcd\001\000\000\000\000\000\000\000'; read c"#))
        #expect(v.voice == "bf_emma" && v.name == "friday")
        v.speak("Hi.")
        #expect(v.isSpeaking)
        #expect(await wait { sink.bytes == Data("abcd".utf8) })
        #expect(await wait { !v.isSpeaking })
        #expect(fake.spoken.isEmpty)
    }

    /// A line that fails, a helper that dies and one that cannot start: the
    /// Mac's voice reads the line.
    @Test(arguments: [#"read a; read b; printf '\001\000\000\000\377\377\377\377'; read c"#, "read a; read b; exit 3", "exit 3"])
    func theMacsVoiceStepsIn(script: String) async {
        let sink = Sink(), fake = FakeSpeech()
        let v = OwnVoice(sink: sink, fallback: fake, helper: helper(script))
        v.speak("Hi.")
        #expect(await wait { fake.spoken == ["Hi."] }, "\(fake.spoken)")
        #expect(sink.bytes.isEmpty)
        let none = OwnVoice(sink: sink, fallback: fake, helper: VoiceHelper(command: { throw VoiceHelper.Failure.notStarted }))
        none.speak("Again.")
        #expect(await wait { fake.spoken.last == "Again." })
    }

    /// Esc: the helper is told to drop the line, and nothing more is played.
    @Test func stopIsPassedOn() async throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("own-voice-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: file) }
        let sink = Sink(), fake = FakeSpeech()
        let v = OwnVoice(sink: sink, fallback: fake, helper: helper("cat > '\(file.path)'"))
        v.speak("A long story.")
        #expect(await wait { (try? String(contentsOf: file, encoding: .utf8))?.contains("long story") == true })
        v.stop()
        #expect(!v.isSpeaking)
        #expect(await wait { (try? String(contentsOf: file, encoding: .utf8))?.contains(#"{"stop":1}"#) == true })
        #expect(fake.spoken.isEmpty && sink.bytes.isEmpty)
        let asked = try String(contentsOf: file, encoding: .utf8).split(separator: "\n")
        #expect(asked.first == "{}", "the model loads before the first line")
        #expect(asked.dropFirst().first == #"{"id":1,"speed":1,"text":"A long story.","voice":"af_heart"}"#)
    }

    /// A new task starts the helper again after it ended in a silence.
    @Test func aTaskWakesTheHelper() async throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("own-voice-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: file) }
        let starts = { ((try? String(contentsOf: file, encoding: .utf8)) ?? "").split(separator: "\n").count }
        let engine: SpeechEngine = OwnVoice(sink: Sink(), helper: helper("read a; echo \"$a\" >> '\(file.path)'"))
        #expect(await wait { starts() == 1 })
        try await Task.sleep(nanoseconds: 200_000_000)
        engine.prepare()
        #expect(await wait { starts() == 2 })
    }

    @Test func anUnknownVoiceIsTheDefaultOne() {
        #expect(OwnVoice(voice: "alloy", sink: Sink(), helper: helper("exit 0")).voice == "af_heart")
        #expect(SpeechSettings.Engine(rawValue: "friday") == .friday)
    }
}
