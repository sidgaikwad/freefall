import AVFoundation
import Foundation

/// Spoken replies: every `say` line is spoken as it arrives.
///
/// The default engine is the on-device voice (AVSpeechSynthesizer): no key,
/// no network. The optional cloud voice uses the OpenAI key the app already
/// keeps for the brain, streams PCM and starts playing on the first chunk.
/// It is off by default and falls back to the on-device voice without a key.
/// `stop()` silences either engine at once (talk shortcut, Esc).
public protocol SpeechEngine: AnyObject {
    var name: String { get }
    /// Queue one line; lines play in order.
    func speak(_ text: String)
    /// Stop now and drop everything queued.
    func stop()
    /// A line is playing or waiting to. Read on the audio thread: the open
    /// microphone hears silence meanwhile, so Freefall never hears itself.
    var isSpeaking: Bool { get }
    /// An answer is coming: load what a line needs.
    func prepare()
}

extension SpeechEngine {
    public func prepare() {}
}

/// What the user picked in Settings > Voice.
public struct SpeechSettings: Equatable, Sendable {
    public enum Engine: String, CaseIterable, Sendable {
        case system  // on-device, default
        case openai  // cloud, optional
        case friday  // Freefall's own voice, on-device (OwnVoice.swift)
    }

    /// Spoken replies are opt-in: off unless the user turned them on.
    public var enabled = false
    public var engine: Engine = .system
    /// On-device: an AVSpeechSynthesisVoice identifier (nil = the system
    /// voice for the user's language). Cloud: an OpenAI voice name. Own
    /// voice: one of `OwnVoice.voices`.
    public var voice: String?
    /// 0...1, 0.5 is normal speed.
    public var rate: Double = 0.5

    public init(enabled: Bool = false, engine: Engine = .system, voice: String? = nil, rate: Double = 0.5) {
        self.enabled = enabled
        self.engine = engine
        self.voice = voice
        self.rate = rate
    }

    public static let cloudVoices = ["alloy", "ash", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer"]
}

public enum Speech {
    /// `text` as it is read out: links by their site, no markup, and at most
    /// `sentences` of it. The whole text stays on screen.
    public static func spoken(_ text: String, sentences: Int = 3, limit: Int = 320) -> String {
        var t = text.replacingOccurrences(of: #"https?://(www\.)?([^/\s"')]+)\S*"#, with: "$2", options: .regularExpression)
        t = t.replacingOccurrences(of: #"(?m)^\s*(#+|[-*]|\d+\.)\s+"#, with: "", options: .regularExpression)
        t = t.replacingOccurrences(of: #"[*_`#]+"#, with: "", options: .regularExpression)
        t = t.split(whereSeparator: \.isWhitespace).joined(separator: " ")
        var out: [String] = []
        t.enumerateSubstrings(in: t.startIndex..., options: .bySentences) { s, _, _, stop in
            if let s { out.append(s) }
            if out.count == sentences { stop = true }
        }
        let short = out.joined().trimmingCharacters(in: .whitespaces)
        guard short.count > limit else { return short }
        let cut = short.prefix(limit)
        return String(cut[..<(cut.lastIndex(of: " ") ?? cut.endIndex)])
    }

    /// Friday's own voice: Irish English where this Mac has one, in the best
    /// quality installed. nil: the system voice for the user's language.
    static func fridayVoice(_ voices: [AVSpeechSynthesisVoice] = AVSpeechSynthesisVoice.speechVoices(),
                            language: String = Locale.preferredLanguages.first ?? "en") -> AVSpeechSynthesisVoice? {
        guard language.hasPrefix("en") else { return nil }
        return voices.filter { $0.language == "en-IE" }.max { $0.quality.rawValue < $1.quality.rawValue }
    }

    /// The engine for these settings, or nil when voice is off. The cloud
    /// voice needs an OpenAI key; without one the on-device voice speaks.
    public static func make(_ s: SpeechSettings, openAIKey: () -> String?) -> SpeechEngine? {
        guard s.enabled else { return nil }
        let local = SystemSpeech(voice: s.engine == .system ? s.voice : nil, rate: s.rate)
        if s.engine == .friday, OwnVoice.downloaded {
            return OwnVoice(voice: s.voice, rate: s.rate, fallback: local)
        }
        if s.engine == .openai, let key = openAIKey()?.trimmingCharacters(in: .whitespacesAndNewlines), !key.isEmpty {
            let voice = s.voice.flatMap { SpeechSettings.cloudVoices.contains($0) ? $0 : nil } ?? "alloy"
            return OpenAISpeech(key: key, voice: voice, rate: s.rate, fallback: local)
        }
        return local
    }
}

// MARK: - On-device

public final class SystemSpeech: NSObject, SpeechEngine, AVSpeechSynthesizerDelegate {
    public let name = "system"
    let synth = AVSpeechSynthesizer()
    private let lock = NSLock()
    /// Lines not finished yet, and when they must be over. The end is a
    /// limit only: a line whose end is never told must not deafen Freefall.
    private var open: Set<ObjectIdentifier> = []
    private var over = 0.0
    let voice: AVSpeechSynthesisVoice?
    let rate: Float

    public init(voice: String? = nil, rate: Double = 0.5) {
        self.voice = voice.flatMap { AVSpeechSynthesisVoice(identifier: $0) } ?? Speech.fridayVoice()
        // AVSpeechUtterance's own scale: 0...1, default 0.5.
        let lo = Double(AVSpeechUtteranceMinimumSpeechRate), hi = Double(AVSpeechUtteranceMaximumSpeechRate)
        self.rate = Float(lo + (hi - lo) * min(1, max(0, rate)))
        super.init()
        synth.delegate = self
    }

    public var isSpeaking: Bool { lock.withLock { !open.isEmpty && ProcessInfo.processInfo.systemUptime < over } }

    func began(_ u: AVSpeechUtterance) {
        lock.withLock {
            open.insert(ObjectIdentifier(u))
            over = max(over, ProcessInfo.processInfo.systemUptime) + 4 + Double(u.speechString.count) * 0.15
        }
    }

    func ended(_ u: AVSpeechUtterance) {
        lock.withLock {
            open.remove(ObjectIdentifier(u))
            if open.isEmpty { over = 0 }
        }
    }

    public func speechSynthesizer(_ s: AVSpeechSynthesizer, didFinish u: AVSpeechUtterance) { ended(u) }
    public func speechSynthesizer(_ s: AVSpeechSynthesizer, didCancel u: AVSpeechUtterance) { ended(u) }

    /// The utterance `speak` plays for a line; nil for a blank one.
    public func utterance(_ text: String) -> AVSpeechUtterance? {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return nil }
        let u = AVSpeechUtterance(string: t)
        u.voice = voice
        u.rate = rate
        return u
    }

    public func speak(_ text: String) {
        guard let u = utterance(text) else { return }
        began(u)
        synth.speak(u)  // queued after anything still speaking
    }

    public func stop() {
        synth.stopSpeaking(at: .immediate)
        lock.withLock { open.removeAll(); over = 0 }
    }

    /// Installed voices for the Settings picker: (identifier, "Name (language)").
    public static var voices: [(id: String, name: String)] {
        AVSpeechSynthesisVoice.speechVoices()
            .sorted { ($0.language, $0.name) < ($1.language, $1.name) }
            .map { ($0.identifier, "\($0.name) (\($0.language))") }
    }
}

// MARK: - Cloud (OpenAI), streamed

/// Where streamed PCM16 24 kHz mono audio goes. `VoicePlayer` plays it.
public protocol PCMSink: AnyObject {
    func play(_ pcm: Data)
    func flush()
}

extension VoicePlayer: PCMSink {}

/// Lines whose sound arrives in pieces: played in order, from the first piece.
public class StreamedSpeech: SpeechEngine {
    public let name: String
    /// 100 ms of PCM16 at 24 kHz: the first chunk played, and each after it.
    static let chunkBytes = 4_800

    /// 1 is normal speed.
    let speed: Double
    let sink: PCMSink
    let fallback: SpeechEngine?
    /// Plain-words errors (never the key), for the client log.
    public var onError: ((String) -> Void)?

    private let lock = NSLock()
    /// Held while a chunk goes to the sink and while `stop` flushes it, so a
    /// stopped line cannot play after the flush. Taken before `lock`; separate
    /// from it so `speak` never waits for the audio engine to start.
    private let output = NSLock()
    private var queue: [String] = []
    private var worker: Task<Void, Never>?
    private var generation = 0
    /// When the sound given to the sink so far has played (system uptime).
    private var playedBy = 0.0

    public var isSpeaking: Bool {
        lock.withLock { worker != nil || ProcessInfo.processInfo.systemUptime < playedBy } || fallback?.isSpeaking == true
    }

    init(name: String, rate: Double, sink: PCMSink, fallback: SpeechEngine?) {
        self.name = name
        // 0.5 -> 1x; 0 -> 0.5x; 1 -> 2x.
        self.speed = pow(2, (min(1, max(0, rate)) - 0.5) * 2)
        self.sink = sink
        self.fallback = fallback
    }

    public func prepare() {}
    /// PCM16 24 kHz mono for one line, in pieces as they are made.
    func audio(for text: String) -> AsyncThrowingStream<Data, Error> { AsyncThrowingStream { $0.finish() } }
    /// "cloud voice", for the client log.
    var label: String { name }

    public func speak(_ text: String) {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return }
        lock.lock()
        queue.append(String(t.prefix(4_000)))
        let start = worker == nil
        let gen = generation
        if start { worker = Task { [weak self] in await self?.drain(gen) } }
        lock.unlock()
    }

    public func stop() {
        // End the line first, then wait for a chunk already in the sink. A
        // worker that let go of `output` can take it again before this thread
        // (NSLock is not fair), so ending the line only once `output` is held
        // let one more of its chunks play.
        lock.lock()
        generation += 1
        queue.removeAll()
        worker?.cancel()
        worker = nil
        playedBy = 0
        lock.unlock()
        output.lock()
        sink.flush()
        output.unlock()
        fallback?.stop()
    }

    /// Hands a chunk to the sink unless its line was stopped.
    private func play(_ pcm: Data, _ gen: Int) -> Bool {
        output.lock()
        defer { output.unlock() }
        guard current(gen) else { return false }
        sink.play(pcm)
        lock.withLock { playedBy = max(playedBy, ProcessInfo.processInfo.systemUptime) + Double(pcm.count) / 48_000 }
        return true
    }

    func next(_ gen: Int) -> String? {
        lock.lock()
        defer { lock.unlock() }
        guard gen == generation, !queue.isEmpty else {
            if gen == generation { worker = nil }
            return nil
        }
        return queue.removeFirst()
    }

    func current(_ gen: Int) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return gen == generation && !Task.isCancelled
    }

    /// One line at a time; each line's audio is scheduled while it streams,
    /// so the player starts on the first chunk and lines stay in order.
    func drain(_ gen: Int) async {
        while let text = next(gen) {
            var pending = Data()
            var played = false
            do {
                for try await bytes in audio(for: text) {
                    guard current(gen) else { return }
                    pending.append(bytes)
                    while pending.count >= Self.chunkBytes {
                        guard play(pending.prefix(Self.chunkBytes), gen) else { return }
                        pending.removeFirst(Self.chunkBytes)
                        played = true
                    }
                }
                guard current(gen) else { return }
                let even = pending.count - pending.count % 2
                if even > 0 {
                    guard play(pending.prefix(even), gen) else { return }
                    played = true
                }
            } catch {
                guard current(gen) else { return }
                onError?("\(label) failed: \(Self.describe(error)); using the Mac's voice")
                if !played { fallback?.speak(text) }
            }
        }
    }

    public enum FetchError: Error, Equatable { case status(Int) }

    static func describe(_ error: Error) -> String {
        if case FetchError.status(let code) = error { return "HTTP \(code)" }
        return (error as? URLError).map { "network error \($0.code.rawValue)" } ?? "error"
    }
}

public final class OpenAISpeech: StreamedSpeech {
    public static let endpoint = URL(string: "https://api.openai.com/v1/audio/speech")!
    public static let model = "gpt-4o-mini-tts"

    /// Bytes of the response body as they arrive; throws on a non-2xx status.
    public typealias Fetch = (URLRequest) -> AsyncThrowingStream<Data, Error>

    let key: String
    let voice: String
    let fetch: Fetch
    override var label: String { "cloud voice" }

    public init(key: String, voice: String = "alloy", rate: Double = 0.5, sink: PCMSink = VoicePlayer(),
                fallback: SpeechEngine? = nil, fetch: @escaping Fetch = OpenAISpeech.urlSessionFetch) {
        self.key = key
        self.voice = voice
        self.fetch = fetch
        super.init(name: "openai", rate: rate, sink: sink, fallback: fallback)
    }

    override func audio(for text: String) -> AsyncThrowingStream<Data, Error> { fetch(request(for: text)) }

    public func request(for text: String) -> URLRequest {
        var r = URLRequest(url: Self.endpoint)
        r.httpMethod = "POST"
        r.timeoutInterval = 20
        r.setValue("Bearer \(key)", forHTTPHeaderField: "Authorization")
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let body: [String: Any] = ["model": Self.model, "input": text, "voice": voice, "response_format": "pcm",
                                   "speed": (speed * 100).rounded() / 100]
        r.httpBody = try? JSONSerialization.data(withJSONObject: body, options: [.sortedKeys])
        return r
    }

    /// URLSession streaming: yields the body in pieces as they arrive.
    public static func urlSessionFetch(_ request: URLRequest) -> AsyncThrowingStream<Data, Error> {
        AsyncThrowingStream { continuation in
            let task = Task {
                do {
                    let (bytes, response) = try await URLSession.shared.bytes(for: request)
                    if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
                        throw FetchError.status(http.statusCode)
                    }
                    var buf = Data()
                    buf.reserveCapacity(chunkBytes)
                    for try await b in bytes {
                        buf.append(b)
                        if buf.count >= chunkBytes {
                            continuation.yield(buf)
                            buf = Data()
                            buf.reserveCapacity(chunkBytes)
                        }
                    }
                    if !buf.isEmpty { continuation.yield(buf) }
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }
}
