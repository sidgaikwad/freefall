import AVFoundation
import Foundation
import Testing
@testable import FreefallClient
@testable import FreefallCore

/// Friday speaks back only with Speak replies on. Off, the client makes no
/// speaker, asks Live for no voice and does not tell the brain to write for the
/// ear. Voice input (push to talk, Live listening) is the same either way.
@Suite struct VoiceOutputTests {
    final class Box<T> { var value: T; init(_ v: T) { value = v } }

    func session(speech: SpeechSettings? = nil, overlay: OverlayController? = nil) -> (ClientSession, Box<[Envelope]>) {
        var cfg = SessionConfig()
        cfg.mode = .dryRun
        cfg.captureEnabled = false
        cfg.inputTap = false
        cfg.speech = speech
        let s = ClientSession(config: cfg, overlay: overlay)
        let sent = Box<[Envelope]>([])
        s.connection.sentTap = { sent.value.append($0) }
        return (s, sent)
    }

    func capabilities(_ sent: [Envelope]) -> [String] {
        guard let create = sent.first(where: { $0.type == EventType.sessionCreate }),
              case .object(let o) = create.data, case .array(let caps) = o["capabilities"] else { return [] }
        return caps.compactMap { if case .string(let c) = $0 { return c } else { return nil } }
    }

    func say(_ text: String) -> Envelope { Envelope(type: EventType.say, ts: 0, data: ["text": .string(text)]) }
    func task(_ state: String, _ notes: [String] = [], id: String = "1", origin: String = "user") -> TaskUpdated {
        TaskUpdated(taskID: id, state: state, title: "t", notes: notes, origin: origin)
    }

    @MainActor @Test(arguments: [false, true])
    func theBrainWritesForTheEarOnlyWithSpeakRepliesOn(on: Bool) {
        let (s, sent) = session(speech: SpeechSettings(enabled: on), overlay: OverlayController())
        #expect((s.speaker != nil) == on)
        s.opened()
        let caps = capabilities(sent.value)
        #expect(caps.contains("say.stream"), "the bubble streams either way")
        #expect(caps.contains("say.spoken") == on, "\(caps)")
        #expect(!s.speakLive, "Live's voice is its own switch")
        s.setSpeech(SpeechSettings(enabled: false), key: { nil })  // switched off in Settings
        #expect(s.speaker == nil && !s.isSpeaking)
    }

    @MainActor @Test func aSayLineIsSpokenAndStaysOnScreen() {
        let overlay = OverlayController()
        let (s, _) = session(overlay: overlay)
        let fake = FakeSpeech()
        s.speaker = fake
        var said: [String] = []
        s.events.say = { said.append($0) }
        let line = "**Done.** See https://www.github.com/a/b?c=1 for it."
        s.handle(say(line))
        #expect(fake.spoken == ["Done. See github.com for it."])
        #expect(overlay.model.bubble?.text == line && said == [line])
        s.stopSpeaking()
        #expect(fake.stops == 1)
        // Live answers for itself.
        s.handle(Envelope(type: EventType.liveState, ts: 0, data: ["on": true, "provider": "fake:x"]))
        s.handle(say("Live answers in text."))
        #expect(fake.spoken.count == 1)
    }

    /// A finished task's result is told once: not after its own say line, not
    /// for a scroll, not for a task the model added, not when it was stopped.
    @MainActor @Test func aSilentTasksResultIsSpoken() {
        let (s, _) = session(overlay: OverlayController())
        let fake = FakeSpeech()
        s.speaker = fake
        s.noteTask(task("active"))
        s.noteTask(task("done", ["seen", "The list is in Claude Code."]))
        #expect(fake.spoken == ["The list is in Claude Code."])
        s.noteTask(task("active", id: "2"))
        s.handle(say("Hi there."))
        s.noteTask(task("done", ["Said hi."], id: "2"))
        #expect(fake.spoken.last == "Hi there." && fake.spoken.count == 2)
        for (i, end) in [task("done", ["instant: scroll 1 1 0 360"], id: "3"), task("done", ["done"], id: "4"),
                         task("done", ["Mine."], id: "5", origin: "model"), task("stopped", ["Half."], id: "6")].enumerated() {
            s.noteTask(task("active", id: "\(i + 3)", origin: end.origin ?? "user"))
            s.noteTask(end)
        }
        #expect(fake.spoken.count == 2, "\(fake.spoken)")
    }

    @Test(arguments: [
        ("Memory is at 74 percent.", "Memory is at 74 percent."),
        ("One. Two. Three. Four.", "One. Two. Three."),
        ("## Steps\n1. Open `Mail`\n- *Send* it", "Steps Open Mail Send it"),
        ("Version 2.5 is out.", "Version 2.5 is out."),
    ])
    func readOutShortAndWithoutMarkup(text: String, spoken: String) {
        #expect(Speech.spoken(text) == spoken)
    }

    @Test func aLongLineIsCutAtAWord() {
        let s = Speech.spoken(String(repeating: "word ", count: 200))
        #expect(s.count <= 320 && s.hasSuffix("word"))
    }

    /// Speaking lasts from the call to the end of the line; a line whose end
    /// is never told is over by itself. Nothing is played.
    @Test func speakingEndsWithTheLine() {
        let v = SystemSpeech()
        #expect(!v.isSpeaking)
        let a = AVSpeechUtterance(string: "Hi"), b = AVSpeechUtterance(string: "there")
        v.began(a)
        v.began(b)
        v.ended(a)
        #expect(v.isSpeaking, "the second line is still to come")
        v.ended(b)
        #expect(!v.isSpeaking)
        v.began(a)
        v.stop()
        #expect(!v.isSpeaking)
    }

    /// Voice input stays: push to talk still streams PCM and ends with input.audio.end.
    @MainActor @Test func pushToTalkStillSendsTheMicrophone() throws {
        let (s, sent) = session()
        s.opened()
        s.beginTalk()
        let before = s.connection.sentFrames
        s.sendAudio(Data(count: 1920), seq: 1)
        s.sendAudio(Data(count: 1920), seq: 2)
        s.endAudio()
        #expect(s.connection.sentFrames == before + 2)
        #expect(sent.value.contains { $0.type == EventType.inputAudioEnd })
    }
}
