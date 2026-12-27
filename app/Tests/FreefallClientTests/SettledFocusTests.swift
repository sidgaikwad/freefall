import Foundation
import Testing

@testable import FreefallClient
@testable import FreefallCore

/// After a line that may move focus the client reports focus once more, when
/// the app has had time to act on it. Without that report the brain never
/// learns that Cmd+L reached the address bar, and asks before every search.
@MainActor @Suite struct SettledFocusTests {
    final class Seen {
        var states: [Envelope] = []
        var due: [(delay: TimeInterval, run: () -> Void)] = []
    }

    func session() -> (ClientSession, Seen) {
        var cfg = SessionConfig()
        cfg.mode = .dryRun
        cfg.inputTap = false
        let s = ClientSession(config: cfg)
        let seen = Seen()
        s.connection.sentTap = { if $0.type == EventType.clientState { seen.states.append($0) } }
        s.appForAX = { _, _ in nil }
        s.settledFocusAfter = { seen.due.append(($0, $1)) }
        return (s, seen)
    }

    func run(_ s: ClientSession, _ line: String, id: String) async {
        var done = false
        s.events.commandDone = { _, _ in done = true }
        s.queue = [WireCommand(cmdID: id, line: line, frameSeq: nil, mode: "dry-run")]
        s.pump()
        for _ in 0..<200 where !done { try? await Task.sleep(nanoseconds: 10_000_000) }
        #expect(done, "\(line)")
    }

    /// The report goes out from a background focus read when AX is allowed.
    func states(_ seen: Seen, reach n: Int) async -> Int {
        for _ in 0..<200 where seen.states.count < n { try? await Task.sleep(nanoseconds: 10_000_000) }
        return seen.states.count
    }

    @Test func aShortcutIsFollowedByOneReportThoughNothingChanged() async {
        let (s, seen) = session()
        await run(s, "press cmd+l", id: "c_000000000001")
        #expect(seen.due.map(\.delay) == [ClientSession.settledFocusDelay])
        s.publishState(force: true)
        let before = seen.states.count
        s.publishState()  // the timer: the same state again is not sent
        #expect(seen.states.count == before)
        seen.due[0].run()
        #expect(await states(seen, reach: before + 1) == before + 1)
        #expect(s.lastRanCmd == "c_000000000001")
    }

    @Test func aWaitKeepsTheReportOfTheLineBeforeIt() async {
        let (s, seen) = session()
        await run(s, "press cmd+t", id: "c_000000000001")
        await run(s, "wait 10", id: "c_000000000002")
        #expect(seen.due.count == 1 && s.settledFocusOwner == "c_000000000001")
    }

    @Test func aNewerLineThatMovesFocusReplacesTheReport() async {
        let (s, seen) = session()
        await run(s, "press cmd+l", id: "c_000000000001")
        await run(s, "type \"cats\"", id: "c_000000000002")
        #expect(seen.due.count == 2)
        let before = seen.states.count
        seen.due[0].run()  // the first line's report: replaced
        try? await Task.sleep(nanoseconds: 100_000_000)
        #expect(seen.states.count == before)
        seen.due[1].run()
        #expect(await states(seen, reach: before + 1) == before + 1)
    }

    /// The brain's limits (src/freefall/server/dispatch.py): it counts no
    /// report within 1.2 s of the line and waits for one until 1.8 s.
    @Test func theReportComesInsideTheBrainsWindow() {
        #expect(ClientSession.settledFocusDelay > 1.2 && ClientSession.settledFocusDelay < 1.8)
    }

    @Test func onlyLinesThatCannotMoveFocusAreLeftOut() {
        for line in ["wait 500", "move 10 10", "scroll 5 5 0 10", "say \"hi\"", "done \"ok\""] {
            #expect(CommandParser.parse(line)?.command?.mayMoveFocus == false, "\(line)")
        }
        for line in ["press cmd+l", "press down", "type \"a\"", "click 5 5", "open Safari", "hold a", "press #3"] {
            #expect(CommandParser.parse(line)?.command?.mayMoveFocus == true, "\(line)")
        }
    }
}
