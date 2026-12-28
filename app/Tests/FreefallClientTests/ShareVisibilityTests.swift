import AppKit
import ScreenCaptureKit
import Testing
@testable import FreefallClient
@testable import FreefallCore

/// The overlay shows in the user's screen shares, and never in the model's
/// frames: two different switches.
@MainActor @Suite struct ShareVisibilityTests {
    @Test func eitherSwitchLetsOthersCaptureTheOverlay() {
        let c = OverlayController()  // never shown: no window
        #expect(c.sharingType == .none)
        c.setVisibleInShares(true)
        #expect(c.sharingType == .readOnly && !c.visibleToCapture)
        c.setVisibleToCapture(false)  // what a new session sets: the model does not see Freefall
        #expect(c.sharingType == .readOnly)
        c.setVisibleInShares(false)
        #expect(c.sharingType == .none)
        c.setVisibleToCapture(true)
        #expect(c.sharingType == .readOnly && !c.visibleInShares)
    }

    /// Opt-in (FREEFALL_LIVE_CAPTURE=1, Screen Recording allowed): both
    /// pictures for real. A star on a plain window of this test: a share
    /// shows it, the model's own filter does not. Only colours are counted;
    /// nothing is stored or sent.
    @Test(.enabled(if: ProcessInfo.processInfo.environment["FREEFALL_LIVE_CAPTURE"] == "1" && CGPreflightScreenCaptureAccess()))
    func aShareShowsTheStarAndTheModelsFrameDoesNot() async throws {
        _ = NSApplication.shared
        let c = OverlayController()
        c.model.visible = false
        c.setVisibleInShares(true)
        c.show()
        defer { c.hide() }
        c.model.set(state: .waiting, text: "Share test")
        for _ in 0..<40 where c.model.capsuleRect == nil { try await Task.sleep(nanoseconds: 50_000_000) }
        try await Task.sleep(nanoseconds: 600_000_000)
        let bar = try #require(c.model.capsuleRect)

        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
        let d = try #require(content.displays.first { $0.displayID == CGMainDisplayID() })
        let me = ProcessInfo.processInfo.processIdentifier
        #expect(content.applications.contains { $0.processID == me })
        func picture(_ filter: SCContentFilter) async throws -> [UInt8] {
            let cfg = SCStreamConfiguration()
            cfg.sourceRect = bar
            cfg.width = Int(bar.width)
            cfg.height = Int(bar.height)
            cfg.showsCursor = false
            let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: cfg)
            var px = [UInt8](repeating: 0, count: image.width * image.height * 4)
            let ctx = try #require(CGContext(data: &px, width: image.width, height: image.height, bitsPerComponent: 8,
                                             bytesPerRow: image.width * 4, space: CGColorSpaceCreateDeviceRGB(),
                                             bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
            ctx.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
            return px
        }
        func difference(_ a: [UInt8], _ b: [UInt8]) -> Double {
            Double(zip(a, b).filter { abs(Int($0) - Int($1)) > 24 }.count) / Double(max(1, a.count))
        }
        let share = SCContentFilter(display: d, excludingWindows: [])
        let model = ScreenCapturer.displayFilter(d, content: content, includeOwn: false, me: me)
        let shared = try await picture(share), seen = try await picture(model)
        c.model.set(state: .idle, text: "")
        try await Task.sleep(nanoseconds: 900_000_000)
        let empty = try await picture(share)
        print("share shows the bar: \(difference(shared, empty)), the model's frame: \(difference(seen, empty))")
        #expect(difference(shared, empty) > 0.05)
        #expect(difference(seen, empty) < 0.01)
    }
}
