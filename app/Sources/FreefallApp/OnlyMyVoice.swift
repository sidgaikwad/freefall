import FreefallClient
import FreefallCore
import SwiftUI

/// Hands-free for one voice: the user reads a few lines once, and from then on
/// "Friday, ..." from somebody else is left alone. The brain does the work
/// (audio/voice_match.py) and keeps what it learned on this Mac.
extension AppState {
    var learningVoice: Bool { voiceLesson?.state == VoiceLearning.read }
    var voiceKnown: Bool { session?.voiceKnown == true }

    /// Shown where it can work, and while it is on: it must be possible to
    /// turn it off after the model was removed.
    var showsOnlyMyVoice: Bool { (status == .connected && session?.voiceKnown != nil) || onlyMyVoice }

    func learnVoice() {
        guard status == .connected, let session, session.voiceKnown != nil, !learningVoice else { return }
        if let problem = checkReadiness(for: .spoken) {
            voiceLesson = VoiceLearning(state: VoiceLearning.failed, again: problem.short)
            return
        }
        voiceLesson = VoiceLearning(state: VoiceLearning.read)  // the brain sends the first line
        session.learnVoice()
        updateHandsFree()
    }

    func stopLearningVoice() {
        guard learningVoice else { return }
        voiceLesson = nil
        session?.stopLearningVoice()
        updateHandsFree()
    }

    func endLesson(_ why: String) {
        guard learningVoice else { return }
        stopLearningVoice()
        voiceLesson = VoiceLearning(state: VoiceLearning.failed, again: why)
    }

    func forgetVoice() {
        session?.forgetVoice()
    }

    func voiceLearning(_ l: VoiceLearning) {
        voiceLesson = l.state == VoiceLearning.forgotten ? nil : l
        if l.state == VoiceLearning.done { onlyMyVoice = true }
        if l.state == VoiceLearning.forgotten { onlyMyVoice = false }
        updateHandsFree()
    }
}

struct OnlyMyVoiceSection: View {
    @ObservedObject var state: AppState

    var body: some View {
        if state.showsOnlyMyVoice {
            Section(header: FormHeader("Only my voice")) {
                if state.learningVoice, let lesson = state.voiceLesson {
                    reading(lesson)
                } else {
                    choices
                }
            }
        }
    }

    private func reading(_ l: VoiceLearning) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(l.n.map { "Read this out loud, \($0) of \(l.of ?? $0)" } ?? "Getting ready").font(T.label)
                Spacer()
                Button("Cancel") { state.stopLearningVoice() }
            }
            if let text = l.text {
                Text("\u{201C}\(text)\u{201D}").font(.title3).fixedSize(horizontal: false, vertical: true)
                Text(l.again ?? "Speak the way you talk to Friday. The next line comes by itself.")
                    .font(T.callout).foregroundStyle(l.again == nil ? P.ink2 : P.cutaway)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .onDisappear { state.stopLearningVoice() }
    }

    @ViewBuilder private var choices: some View {
        if state.voiceKnown || state.onlyMyVoice {
            Toggle(isOn: $state.onlyMyVoice) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Answer only my voice")
                    Text("Hands-free leaves everybody else alone, except when they say stop. The talk keys always work.")
                        .font(T.callout).foregroundStyle(P.ink2)
                }
            }
        }
        HStack(spacing: 8) {
            Button(state.voiceKnown ? "Learn it again" : "Learn my voice") { state.learnVoice() }
            if state.voiceKnown { Button("Delete my voice") { state.forgetVoice() } }
        }
        .disabled(state.status != .connected || state.session?.voiceKnown == nil)
        if let l = state.voiceLesson, l.state == VoiceLearning.failed, let why = l.again {
            Text(why).font(T.callout).foregroundStyle(P.cutaway)
        }
        Text("You read five short lines once. This Mac keeps 512 numbers that describe your voice, no sound, and they never leave it. It is a filter, not a lock: a recording of you, or a very similar voice, can pass. Anything that needs your click still does.")
            .font(T.callout).foregroundStyle(P.ink2)
    }
}
