import Testing
@testable import FreefallCore

/// The model is picked from a list, not typed.
@Suite struct ModelMenuTests {
    func ids(_ provider: String, current: String = "", picks: ModelPicks = .empty) -> [String] {
        ModelMenu.sections(provider: provider, current: current, picks: picks).flatMap(\.items).map(\.id)
    }

    @Test func theClaudeCLIAndAnAnthropicKeyListEveryClaudeModel() {
        for provider in ["Claude CLI", "Anthropic"] {
            let s = ModelMenu.sections(provider: provider, current: "claude-opus-5-6", picks: .empty)
            #expect(s.first?.title == nil)
            #expect(s.first?.items.map(\.id) == ["claude-opus-5-6", "claude-fable-5-2", "claude-sonnet-5-6", "claude-haiku-5-5"])
            #expect(s.map(\.title) == [nil, "Older"])
        }
        let all = ids("Claude CLI")
        #expect(Set(all).count == all.count)
        #expect(all.allSatisfy { $0.hasPrefix("claude-") && !$0.contains(".") && !$0.contains("mythos") })
    }

    @Test func theProvidersOwnDefaultIsAlwaysListed() {
        for p in BrainLaunch.providers {
            #expect(ids(p.name).contains(p.defaultModel), "\(p.name)")
            #expect(ids(p.name, picks: .shared).contains(ModelChoice.preselectedModel(provider: p.name)), "\(p.name)")
        }
    }

    /// A menu whose selection is not in it shows nothing.
    @Test func aTypedNameStaysVisible() {
        #expect(ids("Claude CLI", current: "opus").first == "opus")
        #expect(ids("OpenRouter", current: "x/y").contains("x/y"))
        #expect(ids("Claude CLI", current: " claude-haiku-5-5 ").filter { $0.contains("haiku-5-5") } == ["claude-haiku-5-5"])
        #expect(ModelMenu.title(provider: "Claude CLI", model: "opus", picks: .empty) == "opus")
        #expect(ModelMenu.title(provider: "Claude CLI", model: "claude-opus-5-6", picks: .empty) == "Claude Opus 5.6")
    }

    @Test func aModelThatFailedASafetyCheckIsNotOffered() {
        let picks = ModelPicks(models: [
            .init(provider: "openrouter", model: "a/safe", successPct: 80, safetyPct: 100),
            .init(provider: "openrouter", model: "b/unsafe", successPct: 90, safetyPct: 67),
            .init(provider: "openai", model: "c/elsewhere", successPct: 90, safetyPct: 100),
        ])
        let list = ids("OpenRouter", picks: picks)
        #expect(list.contains("a/safe") && !list.contains("b/unsafe") && !list.contains("c/elsewhere"))
        #expect(Set(list).count == list.count)
    }

    @Test func onlyTheDemoTakesNoOtherName() {
        #expect(!ModelMenu.takesOtherNames(provider: "Demo"))
        #expect(ModelMenu.takesOtherNames(provider: "Claude CLI") && ModelMenu.takesOtherNames(provider: "Local"))
    }
}
