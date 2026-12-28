import Foundation
import FreefallCore
import Testing
@testable import FreefallApp
@testable import FreefallClient

private struct Refused: Error {}

private final class OpenMic: MicrophoneStreaming {
    var onChunk: ((Data) -> Void)?
    var onLevel: ((Double) -> Void)?
    var deviceID: UInt32?
    var refuses = false
    private(set) var starts = 0
    private(set) var open = false

    func start() throws {
        starts += 1
        if refuses { throw Refused() }
        open = true
    }

    func stop() { open = false }
    func emit() { onChunk?(Data(repeating: 0, count: 1920)) }
}

private struct Rig {
    let state: AppState
    let session: ClientSession
    let mic: OpenMic
    let talkMic: OpenMic
    let store: UserDefaults
    let sent: Sent

    final class Sent {
        var wake: [Bool] = []
        var onlyMe: [Bool] = []  // for each time it was turned on
        var voice: [String] = []  // voice.learn
    }
}

/// While Freefall talks, and until the room is quiet again, the brain gets
/// silence: it never hears its own voice. The sound keeps its numbers.
@Test func theOpenMicrophoneHearsNoneOfFreefallsOwnVoice() {
    let mic = OpenMic(), ears = HandsFreeMic(mic: mic)
    var now = 10.0, talking = false
    var heard: [(Data, UInt32)] = []
    ears.clock = { now }
    ears.startWatch = { _ in { } }
    ears.muted = { talking }
    ears.onSound = { heard.append(($0, $1)) }
    ears.start()
    let sound = Data(repeating: 7, count: 1920), silence = Data(count: 1920)
    func hear() -> Data? { mic.onChunk?(sound); return heard.last?.0 }
    #expect(hear() == sound)
    talking = true
    #expect(hear() == silence)
    talking = false
    now += HandsFreeMic.echo / 2
    #expect(hear() == silence, "the room still sounds")
    now += HandsFreeMic.echo
    #expect(hear() == sound)
    #expect(heard.map(\.1) == [1, 2, 3, 4], "no gap for the brain")
    ears.stop()
}

/// A connected app with a speech model on this Mac; nothing connects or listens.
@MainActor
private func rig(_ name: String, brainTakesIt: Bool? = true, voiceKnown: Bool? = nil, speech: String = "parakeet:v3", url: String? = nil) throws -> Rig {
    KeychainStore.service = "ai.freefall.hands-free-tests"
    let suite = "ai.freefall.app.hands-free-tests.\(name)"
    let store = try #require(UserDefaults(suiteName: suite))
    store.removePersistentDomain(forName: suite)
    let mic = OpenMic(), talkMic = OpenMic()
    let s = AppState(store: store, mic: talkMic, wakeMic: mic)
    s.keyIsSaved = { _ in false }
    s.speechModel = speech
    s.provider = "OpenAI"
    s.model = "gpt-6-luna"
    s.consent = Disclosure.Consent(accepted: Set(s.recipients(includeLive: true)))
    s.startAudioWatch = { _ in { } }
    s.handsFreeMic.startWatch = { _ in { } }
    s.readPermissions = { .init(screenRecording: true, accessibility: true, microphone: .allowed) }
    s.recordReadiness = { _ in }
    var config = SessionConfig()
    config.captureEnabled = false
    if let url { config.brainURL = try #require(URL(string: url)) }
    let session = ClientSession(config: config, overlay: s.overlay)
    let sent = Rig.Sent()
    session.connection.sentTap = { env in
        guard case .object(let o) = env.data else { return }
        if env.type == EventType.voiceLearn, case .string(let action)? = o["action"] { sent.voice.append(action) }
        guard env.type == EventType.inputAudioWake, case .bool(let on)? = o["on"] else { return }
        sent.wake.append(on)
        if on { sent.onlyMe.append(o["only_me"] == .bool(true)) }
    }
    s.wire(session)
    s.session = session
    var created = try JSONDecoder().decode(SessionCreated.self, from: Data(#"{"session":"s1","displays":[],"modes":[],"mode":"drive"}"#.utf8))
    created.wake = brainTakesIt
    created.voice_known = voiceKnown
    #expect(session.created(created))
    session.stateTimer?.invalidate()
    return Rig(state: s, session: session, mic: mic, talkMic: talkMic, store: store, sent: sent)
}

@MainActor @Suite(.serialized) struct HandsFreeTests {
    @Test func itIsOffUntilTurnedOnAndThenKept() throws {
        let r = try rig("kept")
        r.state.status = .connected
        #expect(!r.state.handsFree && !r.mic.open && r.sent.wake.isEmpty)
        r.state.setHandsFree(true)
        #expect(r.state.handsFree && r.mic.open && r.sent.wake == [true])
        #expect(r.store.bool(forKey: "handsFree"))
        #expect(AppState(store: r.store, mic: OpenMic(), wakeMic: OpenMic()).handsFree, "on again at the next launch")
        r.state.setHandsFree(false)
        #expect(!r.mic.open && r.sent.wake == [true, false] && !r.store.bool(forKey: "handsFree"))
    }

    @Test func itWaitsForTheConnection() throws {
        let r = try rig("connection")
        r.state.status = .connecting
        r.state.setHandsFree(true)
        #expect(r.state.handsFree && !r.mic.open)
        r.state.status = .connected
        #expect(r.mic.open && r.sent.wake == [true])
        r.state.status = .unreachable("gone")
        #expect(!r.mic.open && r.state.handsFree, "it starts again with the next connection")
    }

    @Test func speechThatGoesToACompanyIsRefused() throws {
        let r = try rig("cloud", speech: "")
        r.state.status = .connected
        #expect(!r.state.showsHandsFree, "no switch where it cannot work")
        r.state.setHandsFree(true)
        #expect(!r.state.handsFree && !r.mic.open)
        #expect(r.state.handsFreeNote == AppState.handsFreeNeedsLocalSpeech)
    }

    @Test func aBrainThatDoesNotTakeItTurnsItOff() throws {
        let r = try rig("old", brainTakesIt: nil)
        r.state.status = .connected
        r.state.setHandsFree(true)
        #expect(!r.state.handsFree && !r.mic.open && r.sent.wake.isEmpty)
        #expect(r.state.handsFreeNote == AppState.handsFreeNeedsLocalSpeech)
    }

    @Test func aBrainOnAnotherComputerNeverHearsIt() throws {
        let r = try rig("remote", url: "wss://192.168.1.20:8765/v1/session")
        r.state.status = .connected
        r.state.setHandsFree(true)
        #expect(!r.state.handsFree && !r.mic.open && r.sent.wake.isEmpty)
    }

    @Test func itPausesForPushToTalkAndTheLockedScreen() throws {
        let r = try rig("pause")
        r.state.status = .connected
        r.state.setHandsFree(true)
        r.state.startListening()
        #expect(r.talkMic.open && !r.mic.open)
        r.state.stopListening()
        #expect(!r.talkMic.open && r.mic.open)
        r.state.screenLocked = true
        r.state.updateHandsFree()
        #expect(!r.mic.open && r.state.handsFree)
        r.state.screenLocked = false
        r.state.updateHandsFree()
        #expect(r.mic.open && r.sent.wake == [true, false, true, false, true])
    }

    @Test func escTwiceTurnsItOffAndThePillsStopDoesNot() throws {
        let r = try rig("esc")
        r.state.status = .connected
        r.state.setHandsFree(true)
        r.session.userStop()
        #expect(r.state.handsFree && r.mic.open)
        r.session.userInput(.killAll)
        #expect(!r.state.handsFree && !r.mic.open)
        #expect(r.state.overlay.model.labelText == AppState.handsFreeStopped)
        r.session.userInput(.killAll)
        #expect(r.state.overlay.model.labelText == ClientSession.stoppedLabel)
    }

    @Test func aMicrophoneThatGoesSilentIsOpenedAgainAndThenGivenUp() throws {
        let r = try rig("watch")
        var now: TimeInterval = 50
        r.state.handsFreeMic.clock = { now }
        r.state.status = .connected
        r.state.setHandsFree(true)
        now += 2
        r.mic.emit()
        now += 2.5
        r.state.handsFreeMic.check()
        #expect(r.mic.starts == 1, "sound came 2.5 s ago")
        now += 1
        r.state.handsFreeMic.check()
        #expect(r.mic.starts == 2 && r.mic.open)
        r.mic.emit()
        r.state.handsFreeMic.check()
        r.mic.refuses = true
        for _ in 0..<3 {
            #expect(r.state.handsFree)
            now += 3
            r.state.handsFreeMic.check()
        }
        #expect(!r.state.handsFree && r.state.handsFreeNote == AppState.handsFreeMicStopped)
    }

    @Test func theBrainsFailureTurnsItOff() throws {
        let r = try rig("failure")
        r.state.status = .connected
        r.state.setHandsFree(true)
        let why = "Hands-free stopped: speech model not ready."
        r.session.handle(Envelope(type: EventType.error, ts: 0, data: ["code": "wake", "message": .string(why)]))
        #expect(!r.state.handsFree && !r.mic.open && r.state.handsFreeNote == why)
    }

    private func heard(_ r: Rig, _ state: String, _ text: String? = nil) {
        var data: [String: JSONValue] = ["state": .string(state)]
        if let text { data["text"] = .string(text) }
        r.session.handle(Envelope(type: EventType.wakeHeard, ts: 0, data: .object(data)))
    }

    @Test func theStarShowsOnlyOnceItsNameIsHeard() throws {
        let r = try rig("star")
        let model = r.state.overlay.model
        r.state.status = .connected
        r.state.setHandsFree(true)
        #expect(model.state == .idle && !r.state.menuBarActivity.isActive, "an open microphone alone shows nothing")
        heard(r, "listening")
        #expect(model.state == .listening && r.state.handsFreeMic.hearing)
        r.session.handle(Envelope(type: EventType.labelUpdated, ts: 0, data: ["label": "Listening"]))
        #expect(model.state == .listening)
        heard(r, "request", "open GitHub")
        #expect(model.state == .thinking && !r.state.handsFreeMic.hearing)
        model.set(state: .idle)
        heard(r, "listening")
        heard(r, "idle")
        #expect(model.state == .idle)
    }

    @Test func aQuestionOnScreenIsNotAnsweredByTheName() throws {
        let r = try rig("question")
        r.state.status = .connected
        r.state.setHandsFree(true)
        let model = r.state.overlay.model
        for busy in [BuddyState.waiting, .working, .thinking] {
            model.set(state: busy)
            heard(r, "listening")
            heard(r, "request", "open GitHub")
            #expect(model.state == busy)
        }
    }

    @Test func aRequestAfterStopRunsAgain() throws {
        let r = try rig("resume")
        r.state.status = .connected
        r.state.setHandsFree(true)
        r.session.userStop()
        #expect(r.session.stopped)
        heard(r, "listening")
        #expect(r.session.stopped)
        heard(r, "request", "open GitHub")
        #expect(!r.session.stopped)
    }

    // Only my voice (OnlyMyVoice.swift).

    private func lesson(_ r: Rig, _ state: String, _ n: Int? = nil, again: String? = nil) {
        var data: [String: JSONValue] = ["state": .string(state)]
        if let n {
            data["text"] = .string("Line \(n)")
            data["n"] = .number(Double(n))
            data["of"] = .number(5)
        }
        if let again { data["again"] = .string(again) }
        r.session.handle(Envelope(type: EventType.voiceLearning, ts: 0, data: .object(data)))
    }

    @Test func learningAVoiceOpensTheMicrophoneAndThenAnswersOnlyThatVoice() throws {
        let r = try rig("learn", voiceKnown: false)
        r.state.status = .connected
        #expect(r.state.showsOnlyMyVoice && !r.state.voiceKnown && !r.state.onlyMyVoice)
        r.state.learnVoice()
        #expect(r.mic.open && r.sent.voice == ["start"] && r.sent.wake.isEmpty, "hands-free itself stays off")
        lesson(r, "read", 1)
        #expect(r.state.voiceLesson?.text == "Line 1" && r.state.voiceLesson?.of == 5)
        lesson(r, "read", 1, again: "Too quiet.")
        #expect(r.state.voiceLesson?.again == "Too quiet.")
        lesson(r, "done")
        #expect(!r.mic.open && r.state.voiceKnown && r.state.onlyMyVoice && !r.state.learningVoice)
        r.state.setHandsFree(true)
        #expect(r.mic.open && r.sent.onlyMe == [true])
        #expect(AppState(store: r.store, mic: OpenMic(), wakeMic: OpenMic()).onlyMyVoice, "kept for the next launch")
    }

    @Test func theSwitchTellsTheBrainAtOnce() throws {
        let r = try rig("switch", voiceKnown: true)
        r.state.status = .connected
        r.state.setHandsFree(true)
        r.state.onlyMyVoice = true
        r.state.onlyMyVoice = false
        #expect(r.sent.onlyMe == [false, true, false] && r.mic.starts == 1, "the microphone stays as it was")
    }

    @Test func deletingTheVoiceAnswersEverybodyAgain() throws {
        let r = try rig("forget", voiceKnown: true)
        r.state.status = .connected
        r.state.onlyMyVoice = true
        r.state.setHandsFree(true)
        r.state.forgetVoice()
        #expect(r.sent.voice == ["forget"] && r.state.onlyMyVoice, "until the brain says it is gone")
        lesson(r, "forgotten")
        #expect(!r.state.voiceKnown && !r.state.onlyMyVoice && r.sent.onlyMe == [true, false])
    }

    @Test func aLessonEndsWithTheTalkKeysTheLockEscAndTheConnection() throws {
        let ends: [(String, (Rig) -> Void)] = [
            ("cancel", { $0.state.stopLearningVoice() }),
            ("keys", { $0.state.startListening() }),
            ("lock", { $0.state.screenLocked = true; $0.state.updateHandsFree() }),
            ("esc", { $0.session.userInput(.killAll) }),
            ("gone", { $0.state.status = .unreachable("gone") }),
        ]
        for (name, end) in ends {
            let r = try rig("lesson-\(name)", voiceKnown: false)
            r.state.status = .connected
            r.state.learnVoice()
            #expect(r.mic.open)
            end(r)
            #expect(!r.mic.open && !r.state.learningVoice, "\(name)")
            #expect(r.sent.voice == ["start", "stop"], "\(name)")
            lesson(r, "read", 2)
            #expect(!r.state.learningVoice, "a late line opens nothing: \(name)")
        }
    }

    @Test func aFailedLessonSaysWhyAndClosesTheMicrophone() throws {
        let r = try rig("lesson-failed", voiceKnown: false)
        r.state.status = .connected
        r.state.learnVoice()
        lesson(r, "failed", again: "It did not work. Try again.")
        #expect(!r.mic.open && r.state.voiceLesson?.again == "It did not work. Try again." && !r.state.onlyMyVoice)
    }

    @Test func aBrainThatCannotTellVoicesApartShowsNothing() throws {
        let r = try rig("no-voices")
        r.state.status = .connected
        #expect(!r.state.showsOnlyMyVoice)
        r.state.learnVoice()
        #expect(!r.mic.open && r.sent.voice.isEmpty)
        r.state.onlyMyVoice = true  // the model was removed since
        #expect(r.state.showsOnlyMyVoice, "it can still be turned off")
    }
}
