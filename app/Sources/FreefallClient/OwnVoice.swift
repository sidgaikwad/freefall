import Foundation
import FreefallCore

/// Freefall's own voice: a small open model (Kokoro-82M) on this Mac, more
/// human than the system's voices. No key, and nothing leaves the Mac. Made by
/// a helper process, `freefall voice` (src/freefall/audio/local_voice.py),
/// that runs only while there is something to say. Without the model, or when the
/// helper fails, the Mac's own voice reads the line.
public final class OwnVoice: StreamedSpeech {
    /// (voice name in the model, name in Settings). The first is the default.
    public static let voices: [(id: String, name: String)] = [
        ("af_heart", "Heart (American)"), ("af_bella", "Bella (American)"),
        ("bf_emma", "Emma (British)"), ("bf_isabella", "Isabella (British)"),
    ]

    /// The brain saves the model here once it is checked (local_speech.py).
    public static var downloaded: Bool {
        let root = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        return FileManager.default.fileExists(atPath: root.appendingPathComponent(
            "Freefall/models/kokoro-82m-v1.0-fp16/model.onnx").path)
    }

    let voice: String
    let helper: VoiceHelper
    override var label: String { "Friday's voice" }

    public init(voice: String? = nil, rate: Double = 0.5, sink: PCMSink = VoicePlayer(), fallback: SpeechEngine? = nil,
                helper: VoiceHelper = .shared()) {
        self.voice = voice.flatMap { v in Self.voices.contains { $0.id == v } ? v : nil } ?? Self.voices[0].id
        self.helper = helper
        super.init(name: "friday", rate: rate, sink: sink, fallback: fallback)
        helper.warm()
    }

    /// The helper ends by itself after a minute of silence: start it again.
    public override func prepare() { helper.warm() }

    override func audio(for text: String) -> AsyncThrowingStream<Data, Error> { helper.speak(text, voice: voice, speed: speed) }
}

/// The helper process and the lines it is working on. One for the whole app:
/// it starts when an answer is coming, ends after a minute of silence and
/// never outlives the last engine that uses it.
public final class VoiceHelper {
    public enum Failure: Error, Equatable { case notStarted, ended, line }

    private static let sharedLock = NSLock()
    nonisolated(unsafe) private static weak var current: VoiceHelper?
    public static func shared() -> VoiceHelper {
        sharedLock.withLock {
            if let current { return current }
            let made = VoiceHelper()
            current = made
            return made
        }
    }

    private let command: () throws -> BrainLaunch.Command
    private let lock = NSLock()
    private var process: Process?
    private var input: FileHandle?
    private var buffer = Data()
    private var lines: [UInt32: AsyncThrowingStream<Data, Error>.Continuation] = [:]
    private var lastID: UInt32 = 0

    init(command: @escaping () throws -> BrainLaunch.Command = { try BrainProcess.tool(["voice"]) }) {
        self.command = command
        signal(SIGPIPE, SIG_IGN)  // a helper that just ended must not end the app
    }

    deinit {
        try? input?.close()  // it ends by itself when nobody can ask it anything
        process?.terminate()
    }

    /// Loads the model ahead of the first line.
    func warm() { lock.withLock { _ = send([:]) } }

    func speak(_ text: String, voice: String, speed: Double) -> AsyncThrowingStream<Data, Error> {
        AsyncThrowingStream { c in
            let id: UInt32? = lock.withLock {
                lastID += 1
                lines[lastID] = c
                if send(["id": Int(lastID), "text": text, "voice": voice, "speed": (speed * 100).rounded() / 100]) { return lastID }
                lines[lastID] = nil
                return nil
            }
            guard let id else { return c.finish(throwing: Failure.notStarted) }
            c.onTermination = { [weak self] end in
                guard case .cancelled = end else { return }
                self?.drop(id)
            }
        }
    }

    private func drop(_ id: UInt32) {
        lock.withLock {
            guard lines.removeValue(forKey: id) != nil else { return }
            _ = send(["stop": Int(id)])
        }
    }

    /// Under `lock`. Starts the helper when it is not running.
    private func send(_ job: [String: Any]) -> Bool {
        guard process?.isRunning == true || start(), let input,
              var line = try? JSONSerialization.data(withJSONObject: job, options: [.sortedKeys]) else { return false }
        line.append(0x0A)
        return (try? input.write(contentsOf: line)) != nil
    }

    private func start() -> Bool {
        guard let cmd = try? command() else { return false }
        let p = Process(), into = Pipe(), from = Pipe()
        p.executableURL = URL(fileURLWithPath: cmd.executable)
        p.arguments = cmd.arguments
        p.environment = BrainLaunch.childEnvironment(base: ProcessInfo.processInfo.environment, keys: [:])
        p.standardInput = into
        p.standardOutput = from
        p.standardError = FileHandle.nullDevice
        buffer = Data()
        from.fileHandleForReading.readabilityHandler = { [weak self, weak p] h in
            let d = h.availableData
            if d.isEmpty { h.readabilityHandler = nil }
            guard let self, let p else { return }
            d.isEmpty ? self.ended(p) : self.received(d, from: p)
        }
        do { try p.run() } catch {
            from.fileHandleForReading.readabilityHandler = nil
            return false
        }
        process = p
        input = into.fileHandleForWriting
        return true
    }

    private func ended(_ p: Process) {
        let open: [AsyncThrowingStream<Data, Error>.Continuation] = lock.withLock {
            guard process === p else { return [] }
            process = nil
            input = nil
            defer { lines = [:] }
            return Array(lines.values)
        }
        for c in open { c.finish(throwing: Failure.ended) }
    }

    private func received(_ d: Data, from p: Process) {
        let events: [(AsyncThrowingStream<Data, Error>.Continuation, Frame)] = lock.withLock {
            guard process === p else { return [] }
            buffer.append(d)
            return Self.frames(&buffer).compactMap { f in
                let c = f.end ? lines.removeValue(forKey: f.id) : lines[f.id]
                return c.map { ($0, f) }
            }
        }
        for (c, f) in events {
            if f.failed { c.finish(throwing: Failure.line) } else if f.end { c.finish() } else { c.yield(f.pcm) }
        }
    }

    struct Frame: Equatable {
        var id: UInt32
        var pcm = Data()
        var end = false
        var failed = false
    }

    /// The whole frames in `buffer`, taken out of it: two little-endian UInt32
    /// (line id, byte count) and the sound. Count 0 ends a line, all ones fails it.
    static func frames(_ buffer: inout Data) -> [Frame] {
        var out: [Frame] = []
        while buffer.count >= 8 {
            let head = [UInt8](buffer.prefix(8))
            func number(_ at: Int) -> UInt32 { (0..<4).reduce(0) { $0 | UInt32(head[at + $1]) << (8 * UInt32($1)) } }
            let id = number(0), count = number(4)
            if count == 0 || count == .max {
                out.append(Frame(id: id, end: true, failed: count == .max))
                buffer = Data(buffer.dropFirst(8))
                continue
            }
            guard buffer.count >= 8 + Int(count) else { break }
            out.append(Frame(id: id, pcm: Data(buffer.dropFirst(8).prefix(Int(count)))))
            buffer = Data(buffer.dropFirst(8 + Int(count)))
        }
        return out
    }
}
