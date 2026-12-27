import Foundation
import FreefallCore

/// The screen is read only while something needs it.
///
/// Capture, the password-field scan of every frame and the element table read
/// after it used to run for as long as the app was connected: up to a third
/// of a core with nothing asked, whenever the screen moved. With
/// `SessionConfig.restsScreen` (the app) all of it stops `restAfter` seconds
/// after the last need, and starts again on the talk key, the command box, a
/// request, or the brain starting work by itself (its label).
///
/// While it rests, client.state says so in `frames_held`. The brain's rule for
/// held frames then does the safe part: nothing is planned, shown or judged on
/// the last picture, only on one that arrives after the rest ended.
extension ClientSession {
    /// The `frames_held` reason while the screen rests (`SCREEN_RESTS` in the
    /// brain's session.py, which wakes it for an outside tool).
    static let restReason = "idle"

    /// What the client sends because the user asked for something.
    static let asksForScreen: Set<String> = [
        EventType.inputTextAppend, EventType.inputAudioEnd, EventType.liveStart, EventType.answerInsert,
        EventType.taskActivate, EventType.driveReply, EventType.confirmReply,
    ]

    /// Something runs, is asked, or is being said right now.
    var needsScreen: Bool {
        if busy || inputUnfinished || live != nil || activeTaskID != nil || microphoneOpen?() == true { return true }
        switch brainLabel {
        case AgentLabel.thinking.rawValue, AgentLabel.working.rawValue, AgentLabel.waiting.rawValue: return true
        default: return false
        }
    }

    /// The user is about to ask (the command box opened): read the screen now,
    /// so the request does not wait for its first picture.
    public func expectRequest() { wakeScreen() }

    /// Twice a second, with the state report.
    func checkScreenRest() {
        let now = clock.now()
        guard let last = screenNeededAt, !needsScreen else { wakeScreen(); return }
        if now - last >= restAfter { restScreen() }
    }

    func restScreen() {
        // Without the preflight's yes, arriving frames are the only proof
        // that Screen Recording works (InputReadiness): keep them coming.
        guard config.restsScreen, !screenResting, !closed, capturing, !sharingStoppedByUser,
              let c = capturer, !c.stopped, screenPermitted() else { return }
        screenResting = true
        cancelCaptureRestart()
        c.stop()
        pendingElements = nil
        framesHeld = nil  // the rest is the reason now
        restSince = clock.now()
        events.log("screen: resting, nothing needs it")
        lastState = nil
        publishState(force: true)
    }

    /// The screen is needed now. The report that ends the rest goes out before
    /// whatever is sent next, so the brain waits for the first new picture.
    func wakeScreen() {
        screenNeededAt = clock.now()
        guard screenResting, !closed else { return }
        screenResting = false
        events.log("screen: reading again")
        lastState = nil
        publishState(force: true)
        // A start that fails now is tried again, as after a system stop. In
        // Private mode the shared app's own retry does that and says why.
        captureRestarts = config.isPrivate ? 0 : 1
        beginCapture()
    }
}
