import CoreGraphics
import Testing

@testable import FreefallClient

/// The star bar (companion off): what it shows when, and that only the user's
/// own pointer opens it.
@Suite struct StarBarTests {
    func face(_ s: BuddyState, _ text: String? = nil, asking: Bool = false, hovered: Bool = false, age: Double = 0) -> StarFace {
        StarFace.face(state: s, text: text ?? s.word, asking: asking, hovered: hovered, age: age)
    }

    @Test func nothingShowsAtRest() {
        #expect(face(.idle) == .hidden)
        #expect(face(.idle, hovered: true) == .hidden)
    }

    @Test func listeningAndWorkingAreTheStarUntilThePointerOpensIt() {
        for s in [BuddyState.listening, .thinking, .working] {
            #expect(face(s) == .star)
            #expect(face(s, hovered: true) == .words)
        }
    }

    @Test func whatNeedsReadingIsInWords() {
        #expect(face(.error, "Microphone unavailable") == .words)
        #expect(face(.paused) == .words)
        #expect(face(.waiting) == .words)
        #expect(face(.done, "Saved to Notes") == .words)
    }

    @Test func theDoneStarFadesAfterAMoment() {
        #expect(face(.done, age: 0.3) == .star)
        #expect(face(.done, age: StarFace.doneFor + 0.1) == .hidden)
    }

    @Test func aQuestionAlwaysShows() {
        for s in BuddyState.allCases { #expect(face(s, asking: true, age: 99) == .question) }
    }

    @Test func onlyTheUsersPointerOpensTheBar() {
        let m = BuddyModel()
        m.barPolled(over: true, byUser: false)  // the agent moved it there, or it was parked there
        #expect(!m.barHovered)
        m.barPolled(over: true, byUser: true)
        #expect(m.barHovered)
        m.barPolled(over: true, byUser: false)  // resting on Stop keeps it open
        #expect(m.barHovered)
        m.barPolled(over: false, byUser: true)
        #expect(!m.barHovered)
    }

    @Test func aLouderVoiceScattersMoreLight() {
        func e(_ l: Double) -> Double { StarView.energy(state: .listening, level: l, time: 0, age: 0, still: false) }
        #expect(e(0) > 0 && e(0.1) > e(0) && e(0.6) > e(0.1) && e(5) <= 1)
        // The voice counts only while listening.
        #expect(StarView.energy(state: .thinking, level: 1, time: 0, age: 0, still: false)
            == StarView.energy(state: .thinking, level: 0, time: 0, age: 0, still: false))
    }

    @Test func theHiddenCompanionsStarTwinklesInAQuietRoom() {
        let c = OverlayController()  // never shown: no window, no timer
        c.model.visible = false
        c.model.set(state: .listening)
        #expect(c.nextInterval() == 1.0 / 60)
        c.model.set(state: .idle)
        #expect(c.nextInterval() == 0.25)
    }
}
