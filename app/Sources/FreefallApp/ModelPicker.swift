import FreefallCore
import SwiftUI

/// The model drop-down in Settings and onboarding. "Other…" turns it into a
/// text field for a name that is not listed, until one is entered.
struct ModelPicker: View {
    let provider: String
    let model: String
    /// The user picked or entered another model.
    let pick: (String) -> Void

    @State private var typing = false
    @State private var typed = ""
    @FocusState private var typingFocused: Bool

    /// The menu row that opens the text field. No provider has such a name.
    private static let other = "\u{0}other"

    var body: some View {
        HStack(spacing: 6) {
            if typing {
                TextField("Model name", text: $typed)
                    .font(.system(.body, design: .monospaced)).textFieldStyle(.roundedBorder)
                    .focused($typingFocused)
                    .onSubmit(enter)
                    .onExitCommand { typing = false }
                Button("Use", action: enter).disabled(typed.trimmingCharacters(in: .whitespaces).isEmpty)
                Button("Cancel") { typing = false }
            } else {
                Picker("Model", selection: Binding(get: { current }, set: choose)) {
                    ForEach(ModelMenu.sections(provider: provider, current: model)) { section in
                        if let title = section.title {
                            Section(title) { rows(section.items) }
                        } else {
                            rows(section.items)
                        }
                    }
                    if ModelMenu.takesOtherNames(provider: provider) {
                        Divider()
                        Text("Other…").tag(Self.other)
                    }
                }
                .labelsHidden().pickerStyle(.menu)
                .accessibilityLabel("Model")
            }
        }
        .onChange(of: provider) { typing = false }
    }

    private var current: String { model.trimmingCharacters(in: .whitespaces) }

    private func rows(_ items: [ModelMenu.Item]) -> some View {
        ForEach(items) { Text($0.title).tag($0.id) }
    }

    private func choose(_ id: String) {
        if id == Self.other {
            typed = ""
            typing = true
            typingFocused = true
        } else if id != current {
            pick(id)
        }
    }

    private func enter() {
        let name = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty else { return }
        typing = false
        if name != current { pick(name) }
    }
}
