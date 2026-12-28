import AppKit
import FreefallClient
import FreefallCore

/// The microphone that stays open while hands-free is on. Apart from push to
/// talk's, so neither can disturb the other. A stream that stops arriving (the
/// microphone was unplugged, the Mac slept) is opened again.
final class HandsFreeMic {
    let mic: any MicrophoneStreaming
    /// Replaced in tests, as in `AppState`.
    var clock: () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }
    var startWatch: (@escaping () -> Void) -> () -> Void = { tick in
        let timer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { _ in tick() }
        timer.tolerance = 0.5
        return { timer.invalidate() }
    }
    /// On the audio thread: 40 ms of sound and its number.
    var onSound: (Data, UInt32) -> Void = { _, _ in }
    /// On the main thread, only while `hearing`.
    var onLevel: (Double) -> Void = { _ in }
    /// The microphone gave no sound `attempts` times in a row.
    var onFailure: () -> Void = {}
    /// Which microphone to open, asked again at every start.
    var device: () -> UInt32? = { nil }

    /// Freefall is talking: the brain gets silence, not Freefall's own voice.
    var muted: () -> Bool = { false }
    /// The room still sounds this long after the last word.
    static let echo: TimeInterval = 0.4

    static let silentAfter: TimeInterval = 3
    static let attempts = 3

    private(set) var running = false
    private var failures = 0
    private var stopWatch: (() -> Void)?
    private let lock = NSLock()
    private var lastSound: TimeInterval?
    private var openedAt: TimeInterval = 0
    private var seq: UInt32 = 0
    private var isHearing = false
    private var talkedAt: TimeInterval?

    init(mic: any MicrophoneStreaming) { self.mic = mic }

    /// Its name was heard and a request is expected: the voice level is shown.
    var hearing: Bool {
        get { lock.withLock { isHearing } }
        set { lock.withLock { isHearing = newValue } }
    }

    func start() {
        guard !running else { return }
        running = true
        failures = 0
        mic.onChunk = { [weak self] chunk in
            guard let self else { return }
            let now = self.clock()
            let talking = self.muted()
            let (n, quiet): (UInt32, Bool) = self.lock.withLock {
                self.lastSound = now
                self.seq &+= 1
                if talking { self.talkedAt = now }
                return (self.seq, now - (self.talkedAt ?? -.infinity) < Self.echo)
            }
            self.onSound(quiet ? Data(count: chunk.count) : chunk, n)
        }
        mic.onLevel = { [weak self] level in
            guard let self, self.hearing else { return }
            DispatchQueue.main.async { if self.hearing { self.onLevel(level) } }
        }
        open()
        stopWatch = startWatch { [weak self] in self?.check() }
    }

    func stop() {
        guard running else { return }
        running = false
        hearing = false
        stopWatch?()
        stopWatch = nil
        mic.onChunk = nil
        mic.onLevel = nil
        mic.stop()
    }

    private func open() {
        lock.withLock { lastSound = nil; openedAt = clock() }
        mic.deviceID = device()
        try? mic.start()  // a refused start gives no sound: `check` tries again
    }

    func check() {
        guard running else { return }
        let (heard, since) = lock.withLock { (lastSound != nil, clock() - (lastSound ?? openedAt)) }
        guard since >= Self.silentAfter else {
            if heard { failures = 0 }
            return
        }
        failures += 1
        mic.stop()
        if failures >= Self.attempts { onFailure() } else { open() }
    }
}

/// Hands-free: say "Friday, ..." instead of holding the talk keys.
extension AppState {
    static let handsFreeNeedsLocalSpeech = "Pick a speech model on this Mac first (Settings > Voice)."
    static let handsFreeMicStopped = "The microphone gave no sound."
    static let handsFreeStopped = "Stopped. Hands-free is off"

    /// The switch in the popover.
    func setHandsFree(_ on: Bool) {
        handsFreeNote = nil
        guard on else { handsFree = false; return }
        guard disclosureAccepted else { needsDisclosure = true; showDisclosure(); return }
        // An open microphone never streams to a company (the brain refuses it too).
        guard voiceKeptLocal || voiceStaysLocal else { handsFreeNote = Self.handsFreeNeedsLocalSpeech; return }
        if let problem = checkReadiness(for: .spoken) {
            handsFreeNote = problem.short
            notify(CompanionNotice(short: problem.short, full: problem.full), state: .error)
            return
        }
        handsFree = true
        if status != .connected && status != .connecting { connect() }
    }

    /// The switch shows where it can work: with a speech model on this Mac.
    var showsHandsFree: Bool { handsFree || handsFreeNote != nil || voiceKeptLocal || voiceStaysLocal }

    /// Off, with the reason under the switch.
    func endHandsFree(_ why: String) {
        guard handsFree else { return }
        handsFree = false
        handsFreeNote = why
    }

    /// Opens or closes the microphone to match: after every change of the
    /// switch, the connection, push to talk, Live and the screen.
    func updateHandsFree() {
        let here = session.map { BrainLaunch.localEndpoint($0.config.brainURL.absoluteString) != nil } ?? false
        let ready = handsFree && status == .connected && disclosureAccepted && forcedMode == nil
        if ready, let session, !session.takesWake || !here {
            endHandsFree(Self.handsFreeNeedsLocalSpeech)  // comes back here with the switch off
            return
        }
        let free = session != nil && !listening && !live && !screenAsleep && !screenLocked
        let wanted = ready && free
        let lesson = learningVoice && status == .connected && here && free
        if learningVoice, !lesson { return stopLearningVoice() }  // comes back here
        if wanted { session?.setWake(true, onlyMe: onlyMyVoice) }
        if wanted || lesson {
            handsFreeMic.start()
        } else if handsFreeMic.running {
            handsFreeMic.stop()
            overlay.model.setMicLevel(0)
        }
        if !wanted { session?.setWake(false) }
    }

    /// Set once in init.
    func wireHandsFreeMic() {
        handsFreeMic.device = { [weak self] in self?.chosenMicrophone }
        handsFreeMic.onSound = { [weak self] pcm, seq in self?.session?.sendWakeAudio(pcm, seq: seq) }
        handsFreeMic.muted = { [weak self] in self?.session?.isSpeaking ?? false }
        handsFreeMic.onLevel = { [weak self] in self?.overlay.model.setMicLevel($0) }
        handsFreeMic.onFailure = { [weak self] in
            self?.endLesson(Self.handsFreeMicStopped)
            self?.endHandsFree(Self.handsFreeMicStopped)
            self?.overlay.model.showError("Hands-free is off: no microphone")
        }
    }

    func wireHandsFree(_ s: ClientSession) {
        s.events.wakeHeard = { [weak self, weak s] w in
            guard let self, let s, self.session === s else { return }
            self.handsFreeMic.hearing = w.state == WakeHeard.listening && self.handsFreeMic.running
            if !self.handsFreeMic.hearing, !self.listening, !self.live { self.overlay.model.setMicLevel(0) }
        }
        s.events.voiceLearning = { [weak self, weak s] l in
            guard let self, let s, self.session === s else { return }
            self.voiceLearning(l)
        }
        s.events.escapedTwice = { [weak self, weak s] in
            guard let self, let s, self.session === s else { return }
            self.stopLearningVoice()
            guard self.handsFree else { return }
            self.endHandsFree("Esc twice turned it off.")
            self.overlay.model.set(state: .paused, text: Self.handsFreeStopped)
        }
    }

    /// No one is talking to a locked or sleeping Mac. Called once at launch.
    func pauseHandsFreeWhileAway() {
        let ws = NSWorkspace.shared.notificationCenter
        let dc = DistributedNotificationCenter.default()
        func watch(_ center: NotificationCenter, _ name: Notification.Name, _ change: @escaping (AppState) -> Void) {
            center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                guard let self else { return }
                change(self)
                self.updateHandsFree()
            }
        }
        watch(ws, NSWorkspace.screensDidSleepNotification) { $0.screenAsleep = true }
        watch(ws, NSWorkspace.screensDidWakeNotification) { $0.screenAsleep = false }
        watch(dc, ClientSession.screenLocked) { $0.screenLocked = true }
        watch(dc, ClientSession.screenUnlocked) { $0.screenLocked = false }
    }

    /// What the popover says under the switch.
    var handsFreeDetail: String {
        if !handsFree { return "Say \u{201C}Friday, \u{2026}\u{201D} without holding keys" }
        if handsFreeMic.running {
            return onlyMyVoice ? "Listening for \u{201C}Friday\u{201D} in your voice" : "Listening for \u{201C}Friday\u{201D} on this Mac"
        }
        return listening || live ? "Paused while you talk" : "Starts when Freefall is connected"
    }
}
