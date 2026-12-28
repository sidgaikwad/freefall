import Foundation
import Testing
@testable import FreefallApp
@testable import FreefallClient
@testable import FreefallCore

/// "Ask before sending a message to Claude Code": the first yes turns it off.
@MainActor @Suite struct RememberedYesTests {
    func session() -> (ClientSession, () -> [String]) {
        var cfg = SessionConfig()
        cfg.mode = .dryRun
        cfg.inputTap = false
        cfg.captureEnabled = false
        cfg.brainURL = URL(string: "ws://127.0.0.1:9/v1/session")!
        let s = ClientSession(config: cfg, overlay: OverlayController())
        var kept: [String] = []
        s.events.remembered = { kept.append($0) }
        s.start()
        return (s, { kept })
    }

    func ask(_ s: ClientSession, _ id: String, remember: String?) {
        var data: [String: JSONValue] = ["confirm_id": .string(id), "summary": .string("Send"), "countdown_s": .number(60)]
        if let remember { data["remember"] = .string(remember) }
        s.handle(Envelope(type: EventType.confirmRequest, ts: 0, data: .object(data)))
    }

    @Test func onlyAYesToAQuestionThatKeepsItIsKept() {
        let (s, kept) = session()
        defer { s.close() }
        ask(s, "a", remember: "code_send")
        s.overlay?.model.onConfirm?("a", false)
        ask(s, "b", remember: nil)
        s.overlay?.model.onConfirm?("b", true)
        #expect(kept().isEmpty)
        ask(s, "c", remember: "code_send")
        s.overlay?.model.onConfirm?("c", true)
        #expect(kept() == ["code_send"])
        #expect(s.capabilities.contains("confirm.remember"))
    }

    @Test func theAppKeepsItAndTheNextSessionSaysSo() throws {
        let name = "RememberedYesTests.\(UUID().uuidString)"
        let d = try #require(UserDefaults(suiteName: name))
        defer { d.removePersistentDomain(forName: name) }
        let url = URL(string: "ws://127.0.0.1:9/v1/session")!
        let state = AppState(store: d)
        #expect(state.askClaudeCode && !state.sessionConfig(at: url).codeSendAllowed)
        state.remember("something_else")
        #expect(state.askClaudeCode)
        state.remember("code_send")
        #expect(!state.askClaudeCode && state.sessionConfig(at: url).codeSendAllowed)
        #expect(!AppState(store: d).askClaudeCode)
    }
}
