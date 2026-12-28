import CoreGraphics
import Foundation
import Testing
@testable import FreefallClient
@testable import FreefallCore

/// Regression: without Input Monitoring macOS can return an input tap that is
/// disabled. It hears no Esc and no takeover, so it must count as no tap.
@Suite struct InputTapStartTests {
    /// A plain port in place of a real tap: needs no permission, hears nothing.
    static func tap(_ clock: SessionClock, enabled: Bool) -> UserInputTap {
        let t = UserInputTap(clock: clock)
        t.createTap = { _, _ in CFMachPortCreate(nil, { _, _, _, _ in }, nil, nil) }
        t.isEnabled = { _ in enabled }
        return t
    }

    @MainActor @Test func aDisabledTapFailsToStartAndIsRemoved() {
        let t = Self.tap(SessionClock(), enabled: false)
        #expect(!t.start())
        #expect(t.error != nil)
        #expect(t.tap == nil && t.source == nil)
    }

    @MainActor @Test func anEnabledTapStarts() {
        let t = Self.tap(SessionClock(), enabled: true)
        #expect(t.start())
        #expect(t.error == nil && t.tap != nil)
        t.stop()
    }

    @MainActor @Test func driveNeverConnectsWithADisabledTap() {
        var cfg = SessionConfig()
        cfg.brainURL = URL(string: "ws://127.0.0.1:9/v1/session")!  // nothing listens here
        cfg.mode = .drive
        cfg.driveConsent = true
        cfg.captureEnabled = false
        let session = ClientSession(config: cfg)
        session.makeTap = { Self.tap($0, enabled: false) }
        var asked: [String] = []
        session.requestPostAccess = { asked.append("post"); return true }
        session.requestListenAccess = { asked.append("listen"); return false }
        var why: String?
        session.events.disconnected = { why = $0 }
        session.start()
        #expect(why == "Drive requires Input Monitoring")
        // Drive asked for posting, then (the tap failed) for Input Monitoring,
        // so macOS lists Freefall there (public #2862, #2379).
        #expect(asked == ["post", "listen"])
        #expect(session.connection.task == nil)
        session.close()
    }

    /// A yes on the overlay reaches the tap: the hand that clicked Allow may
    /// move the mouse away. A no does not, and a click still takes over.
    @MainActor @Test func onlyAYesLetsTheMouseMoveAway() {
        for allowed in [true, false] {
            var cfg = SessionConfig()
            cfg.brainURL = URL(string: "ws://127.0.0.1:9/v1/session")!
            cfg.mode = .drive
            cfg.driveConsent = true
            cfg.captureEnabled = false
            let overlay = OverlayController()  // never shown: no window, no timer
            let session = ClientSession(config: cfg, overlay: overlay)
            session.makeTap = { Self.tap($0, enabled: true) }
            session.requestPostAccess = { true }
            session.start()
            session.handle(Envelope(type: EventType.labelUpdated, ts: 0, data: ["label": .string("Working")]))
            overlay.model.onConfirm?("c1", allowed)
            let now = session.clock.now()
            func moves() -> [InputArbiter.Decision] {
                (0..<5).map { session.tap!.handle(.init(kind: .mouseMove, time: now + 0.5 + Double($0) * 0.01, x: Double($0) * 30, y: 0)) }
            }
            #expect(moves().contains(.interrupt) == !allowed)
            #expect(session.tap!.handle(.init(kind: .mouseDown, time: now + 0.6)) == .interrupt)
            session.close()
        }
    }

    /// "How are you?" with a hand on the mouse is still answered: until the
    /// task does something on the Mac, only motion is no takeover. From its
    /// first command on, and for the next task again, the old rule holds.
    @MainActor @Test func movingTheMouseDoesNotCancelAQuestion() {
        var cfg = SessionConfig()
        cfg.brainURL = URL(string: "ws://127.0.0.1:9/v1/session")!
        cfg.mode = .drive
        cfg.driveConsent = false  // no command can reach the Mac from this test
        cfg.captureEnabled = false
        let session = ClientSession(config: cfg)
        session.makeTap = { Self.tap($0, enabled: true) }
        session.requestPostAccess = { true }
        session.start()
        var at = session.clock.now()
        func moved() -> Bool {
            at += 1
            return (0..<5).map { session.tap!.handle(.init(kind: .mouseMove, time: at + Double($0) * 0.01, x: Double($0) * 30, y: 0)) }
                .contains(.interrupt)
        }
        func task(_ id: UInt64) {
            session.handle(Envelope(type: EventType.taskUpdated, ts: 0, data: [
                "task_id": .number(Double(id)), "title": .string("How are you?"), "state": .string("active"), "origin": .string("user"),
            ]))
            session.handle(Envelope(type: EventType.labelUpdated, ts: 0, data: ["label": .string("Thinking")]))
        }
        task(1)
        #expect(session.acceptsTakeover && session.onlyThinking && !moved())
        for kind in [ObservedInput.Kind.mouseDown, .scroll, .mouseDrag, .keyDown] {
            #expect(session.tap!.handle(.init(kind: kind, time: at + 0.5)) == .interrupt)
        }
        session.handle(Envelope(type: EventType.commands, ts: 0, data: [
            "cmds": .array([.object(["cmd_id": .string("c1"), "line": .string("wait 1"), "mode": .string("drive")])]),
        ]))
        #expect(!session.onlyThinking && moved())
        task(2)
        #expect(session.onlyThinking && !moved())
        session.close()
    }

    /// Background never asks for either (no prompt outside Drive).
    @MainActor @Test func backgroundAsksForNothing() {
        var cfg = SessionConfig()
        cfg.brainURL = URL(string: "ws://127.0.0.1:9/v1/session")!
        cfg.mode = .background
        cfg.captureEnabled = false
        let session = ClientSession(config: cfg)
        session.makeTap = { Self.tap($0, enabled: false) }
        var asked: [String] = []
        session.requestPostAccess = { asked.append("post"); return true }
        session.requestListenAccess = { asked.append("listen"); return true }
        session.start()
        #expect(asked.isEmpty)
        session.close()
    }

    /// CGRequestPostEventAccess and CGRequestListenEventAccess run only when
    /// the preflight says no (public #2379: the app only ever preflighted).
    @Test func accessIsRequestedOnlyWhenThePreflightSaysNo() {
        for (preflight, granted) in [(false, false), (false, true), (true, true)] {
            var requests = 0
            let post = CGEventPoster.ensurePostAccess(preflight: { preflight }, request: { requests += 1; return granted })
            #expect(post == (preflight || granted))
            let listen = UserInputTap.ensureListenAccess(preflight: { preflight }, request: { requests += 1; return granted })
            #expect(listen == (preflight || granted))
            #expect(requests == (preflight ? 0 : 2))
        }
    }
}
