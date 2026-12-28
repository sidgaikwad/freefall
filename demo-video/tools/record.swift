// Records only the apps named on the command line, plus their sound, at full Retina size.
//   record OUT.mov SECONDS bundle.id [bundle.id ...]      ("self" = a test window of its own)
// It ends after SECONDS, or as soon as a file OUT.mov.stop appears.
import AppKit
import AVFoundation
import ScreenCaptureKit

final class Watch: NSObject, SCRecordingOutputDelegate, SCStreamDelegate {
    func recordingOutput(_ o: SCRecordingOutput, didFailWithError e: Error) { print("failed:", e); exit(1) }
    func recordingOutputDidStartRecording(_ o: SCRecordingOutput) { print("started", Date().timeIntervalSince1970); fflush(stdout) }
    func stream(_ s: SCStream, didStopWithError e: Error) { print("stopped:", e); exit(1) }
}

@MainActor func run() async throws {
    let a = CommandLine.arguments, out = URL(fileURLWithPath: a[1]), seconds = Double(a[2])!
    var ids = Set(a.dropFirst(3))
    if ids.remove("self") != nil {
        let w = NSWindow(contentRect: NSRect(x: 300, y: 300, width: 400, height: 240), styleMask: [.titled], backing: .buffered, defer: false)
        w.title = "Recorder test"; w.backgroundColor = .systemTeal; w.isReleasedWhenClosed = false; w.orderFrontRegardless()
        try await Task.sleep(for: .seconds(1))
    }
    let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
    guard let display = content.displays.first(where: { $0.displayID == CGMainDisplayID() }) else { print("no display"); exit(1) }
    let me = ProcessInfo.processInfo.processIdentifier
    let apps = content.applications.filter { ids.contains($0.bundleIdentifier) || (a.contains("self") && $0.processID == me) }
    print("apps:", apps.map { "\($0.applicationName) \($0.processID)" })
    for id in ids where !apps.contains(where: { $0.bundleIdentifier == id }) { print("not running:", id) }
    // Windows that were already open stay out, except the ones numbered in RECORD_WINDOWS ("all" keeps every window).
    let keep = ProcessInfo.processInfo.environment["RECORD_WINDOWS"] ?? "all"
    let old = keep == "all" ? [] : content.windows.filter { w in
        w.owningApplication?.bundleIdentifier == "com.google.Chrome" && !keep.split(separator: ",").contains("\(w.windowID)") || w.owningApplication?.bundleIdentifier == "com.apple.dock" && w.windowLayer > 0
            || w.owningApplication?.bundleIdentifier == "com.apple.TextEdit" && w.title?.contains(ProcessInfo.processInfo.environment["RECORD_NOTE"] ?? "-") != true }
    print("left out:", old.count, "windows")
    let filter = SCContentFilter(display: display, including: apps, exceptingWindows: old)
    let c = SCStreamConfiguration()
    c.width = display.width * 2; c.height = display.height * 2
    c.minimumFrameInterval = CMTime(value: 1, timescale: 60)
    c.showsCursor = true; c.capturesAudio = true; c.captureResolution = .best; c.queueDepth = 8
    c.colorSpaceName = CGColorSpace.sRGB
    let watch = Watch(), stream = SCStream(filter: filter, configuration: c, delegate: watch)
    let r = SCRecordingOutputConfiguration()
    r.outputURL = out; r.videoCodecType = .hevc; r.outputFileType = .mov
    try? FileManager.default.removeItem(at: out)
    let stop = out.path + ".stop"
    try? FileManager.default.removeItem(atPath: stop)
    try stream.addRecordingOutput(SCRecordingOutput(configuration: r, delegate: watch))
    try await stream.startCapture()
    let end = Date().addingTimeInterval(seconds)
    while Date() < end, !FileManager.default.fileExists(atPath: stop) { try await Task.sleep(for: .milliseconds(100)) }
    try await stream.stopCapture()
    try await Task.sleep(for: .milliseconds(700))
    try? FileManager.default.removeItem(atPath: stop)
    print("done"); exit(0)
}

NSApplication.shared.setActivationPolicy(.accessory)
Task { @MainActor in do { try await run() } catch { print("error:", error); exit(1) } }
NSApplication.shared.run()
