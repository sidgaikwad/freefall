import SwiftUI

/// What the star bar shows. Pure, so the rule is unit tested.
///
/// With the companion off (Settings, Show the orange cursor) this small glass
/// bar at the bottom centre of the screen is Freefall's only sign of life: a
/// glowing star while it listens and works, a few words when there is
/// something to read, and nothing at all at rest.
public enum StarFace: Equatable, Sendable {
    case hidden
    /// The star alone, 70 x 20 points.
    case star
    /// The star, a few words, and Stop while a task can be stopped.
    case words
    /// A confirmation: Cancel and Allow.
    case question

    /// How long the green star of a finished task stays, seconds.
    public static let doneFor = 1.2

    /// `age` is the time since the state began; `hovered` is the user's
    /// pointer over the bar, which opens it to show the step and Stop.
    public static func face(state: BuddyState, text: String, asking: Bool, hovered: Bool, age: Double) -> StarFace {
        if asking { return .question }
        switch state {
        case .idle: return .hidden
        case .listening, .thinking, .working: return hovered && !text.isEmpty ? .words : .star
        // Something to read. Paused and an error go by themselves (BuddyModel.stateReset).
        case .waiting, .paused, .error: return .words
        case .done:
            if text != BuddyState.done.word && !text.isEmpty { return .words }
            return age < doneFor ? .star : .hidden
        }
    }
}

/// The star's colour, animatable, so a change of state fades.
struct StarTint: Equatable {
    var r: Double, g: Double, b: Double

    static func of(_ s: BuddyState) -> StarTint {
        switch s {
        case .idle, .listening, .working: return StarTint(r: 0.59, g: 0.84, b: 1.00)
        case .thinking: return StarTint(r: 0.73, g: 0.67, b: 1.00)
        case .waiting, .paused: return StarTint(r: 1.00, g: 0.78, b: 0.41)
        case .error: return StarTint(r: 1.00, g: 0.43, b: 0.47)
        case .done: return StarTint(r: 0.49, g: 0.94, b: 0.71)
        }
    }

    func color(_ alpha: Double) -> Color { Color(.sRGB, red: r, green: g, blue: b, opacity: max(0, min(1, alpha))) }
}

/// A tiny star that scatters light in every direction. The light reaches
/// further the louder the voice (listening); it drifts while thinking and
/// glows calmly while working. Drawn past its frame, so the glow is not cut.
struct StarView: View, Animatable {
    var tint: StarTint
    let state: BuddyState
    /// Voice level, 0 to 1 (BuddyModel.micLevel).
    let level: Double
    let time: Double
    /// How far the sparks have travelled (BuddyModel.Pose.spark).
    let spark: Double
    /// Seconds since the state began: the done flash.
    let age: Double

    init(state: BuddyState, level: Double, time: Double, spark: Double, age: Double) {
        self.tint = .of(state)
        self.state = state
        self.level = level
        self.time = time
        self.spark = spark
        self.age = age
    }

    var animatableData: AnimatablePair<Double, AnimatablePair<Double, Double>> {
        get { AnimatablePair(tint.r, AnimatablePair(tint.g, tint.b)) }
        set { tint = StarTint(r: newValue.first, g: newValue.second.first, b: newValue.second.second) }
    }

    /// Points drawn around the centre, more than the bar itself.
    static let canvas = CGSize(width: 112 * StarBar.scale, height: 64 * StarBar.scale)

    struct Ray { var angle, phase, size: Double }
    struct Spark { var angle, offset, speed: Double }
    static let rays: [Ray] = (0..<34).map { i in
        let d = Double(i)
        return Ray(angle: d / 34 * 2 * .pi + sin(d * 7.3) * 0.12, phase: d * 2.39, size: 0.5 + 0.5 * abs(sin(d * 3.1)))
    }
    static let sparks: [Spark] = (0..<30).map { i in
        let d = Double(i)
        return Spark(angle: d * 2.399, offset: (d * 0.618).truncatingRemainder(dividingBy: 1),
                     speed: 0.5 + (d * 0.37).truncatingRemainder(dividingBy: 1) * 0.7)
    }

    /// How bright and far the light is, 0 to 1. A quiet voice still shows:
    /// the root lifts the low end of the level.
    static func energy(state: BuddyState, level: Double, time: Double, age: Double, still: Bool) -> Double {
        switch state {
        case .listening: return min(1, 0.18 + 0.82 * max(0, min(1, level)).squareRoot())
        case .working: return still ? 0.3 : 0.3 + 0.12 * sin(time * 2.5)
        case .done: return min(1, 0.2 + max(0, 1 - age * 1.3))
        default: return 0.2
        }
    }

    var body: some View {
        let still = Theme.Motion.reduce
        // Reduce Motion: no drift, twinkle or sparks; only the voice moves it.
        let t = still ? 0 : time
        let e = Self.energy(state: state, level: level, time: t, age: age, still: still)
        Canvas { ctx, size in
            ctx.blendMode = .plusLighter
            ctx.translateBy(x: size.width / 2, y: size.height / 2)
            ctx.scaleBy(x: StarBar.scale, y: StarBar.scale)
            if state == .thinking && !still { ctx.translateBy(x: sin(t * 3.2) * 13, y: 0) }
            var halo = ctx
            halo.scaleBy(x: 1.7, y: 1)
            let r = 9 + 10 * e
            halo.fill(Path(ellipseIn: CGRect(x: -r, y: -r, width: 2 * r, height: 2 * r)), with: .radialGradient(
                Gradient(stops: [.init(color: tint.color(0.55), location: 0), .init(color: tint.color(0.18), location: 0.4),
                                 .init(color: tint.color(0), location: 1)]), center: .zero, startRadius: 0, endRadius: r))
            for ray in Self.rays {
                let twinkle = 0.45 + 0.55 * abs(sin(t * 3.4 * ray.size + ray.phase))
                let l = (3 + 13 * e) * ray.size * twinkle
                let end = CGPoint(x: cos(ray.angle) * l * 1.75, y: sin(ray.angle) * l * 0.72)
                var p = Path()
                p.move(to: .zero)
                p.addLine(to: end)
                ctx.stroke(p, with: .linearGradient(
                    Gradient(stops: [.init(color: .white.opacity(0.9), location: 0), .init(color: tint.color(0.6), location: 0.35),
                                     .init(color: tint.color(0), location: 1)]), startPoint: .zero, endPoint: end),
                    style: StrokeStyle(lineWidth: 0.5, lineCap: .round))
            }
            if !still {
                for s in Self.sparks {
                    let f = (spark * s.speed + s.offset).truncatingRemainder(dividingBy: 1)
                    let d = 3 + f * (8 + 15 * e), w = 0.84 * (1 - f * 0.5)
                    ctx.fill(Path(ellipseIn: CGRect(x: cos(s.angle) * d * 1.6 - w / 2, y: sin(s.angle) * d * 0.7 - w / 2, width: w, height: w)),
                             with: .color(tint.color((1 - f) * (0.35 + 0.65 * e))))
                }
            }
            let core = 1.5 + 1.3 * e
            var star = Path()
            for i in 0..<8 {
                let a = Double(i) * .pi / 4, m = i % 2 == 0 ? core * 1.7 : core * 0.42
                let p = CGPoint(x: cos(a) * m, y: sin(a) * m)
                if i == 0 { star.move(to: p) } else { star.addLine(to: p) }
            }
            star.closeSubpath()
            ctx.fill(star, with: .color(.white))
        }
        .frame(width: Self.canvas.width, height: Self.canvas.height)
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

/// Apple's glass where the system has it (macOS 26), the app's material
/// before that, and a solid surface with Reduce Transparency or Increase
/// Contrast. Tinted dark, so the white star shows over a white window too.
struct StarGlass: ViewModifier {
    func body(content: Content) -> some View {
        if Theme.Accessibility.reduceTransparency || Theme.Accessibility.increaseContrast {
            content.background(Capsule().fill(Theme.Palette.stratos)).overlay(Capsule().stroke(.white.opacity(0.5), lineWidth: 1))
        } else {
            glass(content)
        }
    }

    @ViewBuilder func glass(_ content: Content) -> some View {
        #if compiler(>=6.2)
        if #available(macOS 26, *) {
            content.glassEffect(.regular.tint(Theme.Palette.stratos.opacity(0.38)), in: Capsule())
                .overlay(rim)
        } else {
            material(content)
        }
        #else
        material(content)
        #endif
    }

    /// The light along the glass edge, brightest at the top.
    var rim: some View {
        Capsule().strokeBorder(LinearGradient(colors: [.white.opacity(0.65), .white.opacity(0.12), .white.opacity(0.30)],
                                              startPoint: .top, endPoint: .bottom), lineWidth: 0.5)
            .allowsHitTesting(false)
    }

    func material(_ content: Content) -> some View {
        content
            .background(Capsule().fill(.ultraThinMaterial).overlay(Capsule().fill(Theme.Palette.stratos.opacity(0.45))))
            .overlay(rim)
            .shadow(color: .black.opacity(0.22), radius: 6, y: 3)
    }
}

/// The bar itself: the star, the words or the question, on glass.
struct StarBar: View {
    @ObservedObject var model: BuddyModel
    let time: Double

    /// The whole bar, its words and its buttons are this much larger than
    /// the companion's pill.
    static let scale: CGFloat = 1.25
    static let starSize = CGSize(width: 56 * scale, height: 16 * scale)
    static let wordsHeight: CGFloat = 28 * scale

    var star: some View {
        StarView(state: model.state, level: model.micLevel, time: time, spark: model.pose.spark, age: model.stateAge(at: time))
            .animation(.easeInOut(duration: Theme.Duration.base), value: model.state)
    }

    var body: some View {
        let face = model.starFace(at: time), k = Self.scale
        Group {
            switch face {
            case .hidden, .star:
                Color.clear.frame(width: Self.starSize.width, height: Self.starSize.height)
                    .overlay(star)
                    .modifier(StarGlass())
                    .accessibilityElement()
                    .accessibilityLabel("Freefall, \(model.labelText)")
            case .words:
                HStack(spacing: 6 * k) {
                    Color.clear.frame(width: 24 * k, height: 16 * k).overlay(star.scaleEffect(0.8))
                    Text(model.labelText).font(Theme.Typography.label(k)).foregroundStyle(.white).lineLimit(1)
                        .accessibilityLabel("Freefall, \(model.labelText)")
                    if BuddyModel.acts(model.state) || model.state == .listening || model.state == .paused, model.state != .error, model.state != .done {
                        StopButton(scale: k) { model.onStop?() }
                    }
                }
                .fixedSize()
                .padding(.leading, 6 * k)
                .padding(.trailing, (model.state == .error || model.state == .done ? 12 : 2) * k)
                // A pause keeps the width it had, so Stop stays under the pointer.
                .frame(minWidth: model.holdWidth, alignment: .trailing)
                .frame(height: Self.wordsHeight)
                .modifier(StarGlass())
                .accessibilityElement(children: .contain)
            case .question:
                ConfirmSlot(model: model, time: time, onBar: true, control: .capsule)
            }
        }
        .fixedSize()
        // The glass is dark: the text and buttons on it use the dark colours.
        .environment(\.colorScheme, .dark)
        .opacity(face == .hidden ? 0 : 1)
        .scaleEffect(face == .hidden ? 0.6 : 1)
        .animation(Theme.Motion.snappy, value: face)
    }
}
