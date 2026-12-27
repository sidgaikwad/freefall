import Foundation

/// The models Settings and onboarding list for a provider, so nobody has to
/// know a model's id. A name not listed can still be typed ("Other…").
public enum ModelMenu {
    public struct Item: Equatable, Sendable, Identifiable {
        /// What the provider is asked for.
        public let id: String
        /// What the user reads.
        public let title: String
        public init(id: String, title: String) {
            self.id = id
            self.title = title
        }
    }

    public struct Section: Equatable, Sendable, Identifiable {
        /// nil: no heading, the models to pick from first.
        public let title: String?
        public let items: [Item]
        public var id: String { title ?? "" }
        public init(title: String?, items: [Item]) {
            self.title = title
            self.items = items
        }
    }

    /// Anthropic's own names, for the Claude CLI and for an Anthropic key.
    /// https://platform.claude.com/docs/en/about-claude/model-deprecations
    /// lists which are served (checked 27 December 2026). Left out: the Mythos
    /// models, which only approved organizations can use, and models with a
    /// retirement date.
    public static let claude: [Item] = [
        Item(id: "claude-opus-5-6", title: "Claude Opus 5.6"),
        Item(id: "claude-fable-5-2", title: "Claude Fable 5.2 (strongest, uses most)"),
        Item(id: "claude-sonnet-5-6", title: "Claude Sonnet 5.6 (faster)"),
        Item(id: "claude-haiku-5-5", title: "Claude Haiku 5.5 (fastest)"),
    ]
    public static let olderClaude: [Item] = [
        Item(id: "claude-opus-5-5", title: "Claude Opus 5.5"),
        Item(id: "claude-opus-5", title: "Claude Opus 5"),
        Item(id: "claude-opus-4-8", title: "Claude Opus 4.8"),
        Item(id: "claude-opus-4-7", title: "Claude Opus 4.7"),
        Item(id: "claude-opus-4-6", title: "Claude Opus 4.6"),
        Item(id: "claude-fable-5-1", title: "Claude Fable 5.1"),
        Item(id: "claude-fable-5", title: "Claude Fable 5"),
        Item(id: "claude-sonnet-5-5", title: "Claude Sonnet 5.5"),
        Item(id: "claude-sonnet-5", title: "Claude Sonnet 5"),
        Item(id: "claude-sonnet-4-6", title: "Claude Sonnet 4.6"),
        Item(id: "claude-haiku-4-5", title: "Claude Haiku 4.5"),
    ]

    /// The list for `provider`, always with `current` in it, so the menu
    /// shows what is in use also when its name was typed. Elsewhere than
    /// Anthropic: the provider's default, and its models that passed every
    /// safety check of the benchmark.
    public static func sections(provider name: String, current: String, picks: ModelPicks = .shared) -> [Section] {
        let p = BrainLaunch.provider(named: name)
        var out: [Section]
        switch p.vendor {
        case "claude-cli", "anthropic":
            out = [Section(title: nil, items: claude), Section(title: "Older", items: olderClaude)]
        case "chatgpt":
            out = [Section(title: nil, items: [Item(id: p.defaultModel, title: "Your plan's own choice")])]
        default:
            var ids = [ModelChoice.preselectedModel(provider: name, picks: picks), p.defaultModel]
            ids += picks.models.filter { $0.provider == p.vendor && $0.safe }.map(\.model)
            var seen = Set<String>()
            out = [Section(title: nil, items: ids.filter { seen.insert($0).inserted }.map { Item(id: $0, title: $0) })]
        }
        let model = current.trimmingCharacters(in: .whitespaces)
        if !model.isEmpty, !out.contains(where: { $0.items.contains { $0.id == model } }) {
            out.insert(Section(title: "In use", items: [Item(id: model, title: model)]), at: 0)
        }
        return out
    }

    /// Whether a name of one's own makes sense: not for the scripted Demo.
    public static func takesOtherNames(provider name: String) -> Bool {
        !BrainLaunch.provider(named: name).scripted
    }

    /// The words the closed menu shows for `model`.
    public static func title(provider name: String, model: String, picks: ModelPicks = .shared) -> String {
        let id = model.trimmingCharacters(in: .whitespaces)
        return sections(provider: name, current: id, picks: picks).flatMap(\.items).first { $0.id == id }?.title ?? id
    }
}
