import Foundation
import Testing

@testable import FreefallClient
@testable import FreefallCore

/// The app reads the screen only while something needs it. No capture and no
/// permission prompt here: the start is replaced, the stop runs on a capturer
/// that never started.
@MainActor @Suite struct ScreenRestTests {
    final class Seen {
        var sent: [Envelope] = []
        var starts = 0
        /// `frames_held` of the last client.state.
        var held: String? {
            guard case .object(let o)? = sent.last(where: { $0.type == EventType.clientState })?.data,
                  case .string(let s)? = o["frames_held"] else { return nil }
            return s
        }
    }

    func session(rests: Bool = true, private isPrivate: Bool = false) -> (ClientSession, Seen) {
        var cfg = SessionConfig()
        cfg.mode = .dryRun
        cfg.inputTap = false
        cfg.restsScreen = rests
        if isPrivate { cfg.captureMode = .app; cfg.targetApp = "PrivateTestTarget" }
        let s = ClientSession(config: cfg)
        let seen = Seen()
        s.connection.sentTap = { seen.sent.append($0) }
        s.appForAX = { _, _ in nil }
        s.processByName = { _ in nil }
        s.screenPermitted = { true }
        s.beginCapture = { [unowned s] in
            seen.starts += 1
            s.capturer = s.newCapturer()
            s.capturing = true
        }
        s.capturer = s.newCapturer()
        s.capturing = true
        s.restAfter = 0
        return (s, seen)
    }

    func label(_ s: ClientSession, _ l: String) {
        s.handle(Envelope(type: EventType.labelUpdated, ts: 0, data: ["label": .string(l)]))
    }

    func task(_ s: ClientSession, _ state: String) {
        s.handle(Envelope(type: EventType.taskUpdated, ts: 0,
                          data: ["task_id": "1", "title": "Open Safari", "state": .string(state), "notes": []]))
    }

    /// Two ticks: the first notes the time, the second finds nothing since.
    func idle(_ s: ClientSession) { s.checkScreenRest(); s.checkScreenRest() }

    @Test func theScreenRestsWhenNothingNeedsItAndTheBrainIsTold() {
        let (s, seen) = session()
        idle(s)
        #expect(s.screenResting && s.capturer?.stopped == true)
        #expect(seen.held == ClientSession.restReason)
        idle(s)
        #expect(seen.starts == 0)
    }

    @Test func itKeepsReadingForAWhileAfterTheLastNeed() {
        let (s, _) = session()
        s.restAfter = 60
        idle(s)
        #expect(!s.screenResting && s.capturer?.stopped == false)
    }

    @Test func aRunningTaskOrAnOpenMicrophoneKeepsIt() {
        for l in ["Thinking", "Working", "Waiting for you"] {
            let (s, _) = session()
            label(s, l)
            idle(s)
            #expect(!s.screenResting, "\(l)")
            label(s, "Listening")  // the brain's resting label
            idle(s)
            #expect(s.screenResting, "\(l) ended")
        }
        let (s, _) = session()
        task(s, "active")
        label(s, "Paused")  // a touch paused it; it goes on by itself
        idle(s)
        #expect(!s.screenResting)
        task(s, "stopped")
        idle(s)
        #expect(s.screenResting)
        let (m, _) = session()
        m.microphoneOpen = { true }
        idle(m)
        #expect(!m.screenResting)
    }

    /// The report that ends the rest is on the wire before the request, so the
    /// brain never plans the request on the picture from before the rest.
    @Test func aRequestEndsTheRestBeforeItGoesOut() throws {
        let (s, seen) = session()
        idle(s)
        seen.sent = []
        s.sendText("open Safari")
        #expect(!s.screenResting && seen.starts == 1 && s.capturer?.stopped == false)
        #expect(seen.held == nil)
        let state = try #require(seen.sent.firstIndex { $0.type == EventType.clientState })
        let ask = try #require(seen.sent.firstIndex { $0.type == EventType.inputTextAppend })
        #expect(state < ask)
    }

    @Test func theTalkKeyTheCommandBoxAndTheBrainWakeItToo() {
        for wake in [{ $0.beginTalk() }, { $0.expectRequest() }, { label($0, "Thinking") }] as [(ClientSession) -> Void] {
            let (s, seen) = session()
            idle(s)
            #expect(s.screenResting)
            wake(s)
            wake(s)
            #expect(!s.screenResting && seen.starts == 1)
        }
    }

    @Test func framesKeepTheirNumberingAndALateOneIsDropped() {
        let (s, _) = session()
        s.lastFrameSeq = 40
        idle(s)
        var frames = 0
        s.events.frame = { _ in frames += 1 }
        let d = DisplayGeometry(id: 1, x: 0, y: 0, widthPt: 100, heightPt: 100, scale: 1)
        s.sendFrame(CapturedFrame(jpeg: Data(), seq: 41, ts: 0, width: 100, height: 100, display: d))
        #expect(frames == 0 && s.lastFrameSeq == 40)
        s.expectRequest()
        #expect(s.capturer?.seq == 40)
    }

    @Test func itNeverRestsWhereCaptureMustGoOnOrIsAlreadyOver() {
        let (cli, _) = session(rests: false)  // freefall-client and the benches
        idle(cli)
        #expect(!cli.screenResting && cli.capturer?.stopped == false)
        let (unsure, _) = session()  // only arriving frames prove the permission
        unsure.screenPermitted = { false }
        idle(unsure)
        #expect(!unsure.screenResting)
        let (failed, seen) = session()
        failed.capturing = false
        idle(failed)
        failed.expectRequest()
        #expect(!failed.screenResting && seen.starts == 0)
    }

    @Test func theUserStoppingTheShareStaysStopped() {
        let (s, seen) = session()
        s.userStoppedSharing(s.capturer!)
        idle(s)
        s.sendText("open Safari")
        #expect(!s.screenResting && seen.starts == 0)
    }

    /// A display that wakes or an app that launches does not start it either.
    @Test func nothingButANeedEndsTheRest() {
        let (s, seen) = session()
        s.captureStopped(s.capturer!)  // a restart was waiting
        idle(s)
        #expect(s.screenResting && s.captureRestart == nil)
        s.screensWoke()
        #expect(s.captureRestart == nil && seen.starts == 0)
    }

    /// A start that fails right after a rest is tried again; Private mode says
    /// at once what to do instead.
    @Test func aFailedStartAfterARestIsTriedAgain() {
        let gone = NSError(domain: "SCStreamErrorDomain", code: -3815)
        let (s, _) = session()
        idle(s)
        s.expectRequest()
        s.captureStartFailed(s.capturer!, error: gone, permitted: true)
        #expect(s.captureRestart != nil)
        s.close()
        let (p, _) = session(private: true)
        idle(p)
        #expect(p.screenResting)
        p.expectRequest()
        p.captureStartFailed(p.capturer!, error: NSError(domain: "Freefall", code: 2), permitted: true)
        #expect(p.captureRestart == nil && !p.capturing)
    }
}
