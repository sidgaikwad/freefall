import Testing

@testable import FreefallApp

/// A question left unanswered is a no, so its wait must be long enough to
/// answer: 3 s ended tasks before the user could reach Allow.
@MainActor @Suite struct CountdownTests {
    @Test func aQuestionWaitsLongEnoughToAnswer() {
        #expect(AppState.defaultCountdown == 20)
        #expect(AppState.clampedCountdown(0) == 1)
        #expect(AppState.clampedCountdown(45) == 45)
        #expect(AppState.clampedCountdown(600) == 60)  // the brain stops waiting at 60 s
    }
}
