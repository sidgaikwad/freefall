import Foundation
import CoreText
let a = CommandLine.arguments
let d = CTFontManagerCreateFontDescriptorsFromURL(URL(fileURLWithPath: a[1]) as CFURL) as! [CTFontDescriptor]
var f = CTFontCreateWithFontDescriptor(d[0], 1000, nil)
if a.count > 3, let w = Double(a[3]) { f = CTFontCreateCopyWithAttributes(f, 1000, nil, CTFontDescriptorCreateWithAttributes([kCTFontVariationAttribute: [NSNumber(value: 0x77676874): w]] as CFDictionary)) }
FileHandle.standardError.write((CTFontCopyFullName(f) as String + "\n").data(using: .utf8)!)
let s = NSAttributedString(string: a[2], attributes: [NSAttributedString.Key(kCTFontAttributeName as String): f, NSAttributedString.Key(kCTKernAttributeName as String): -28])
var out: [[Any]] = []
for r in CTLineGetGlyphRuns(CTLineCreateWithAttributedString(s)) as! [CTRun] {
  let n = CTRunGetGlyphCount(r); var g = [CGGlyph](repeating: 0, count: n), p = [CGPoint](repeating: .zero, count: n)
  CTRunGetGlyphs(r, CFRange(location: 0, length: n), &g); CTRunGetPositions(r, CFRange(location: 0, length: n), &p)
  for i in 0..<n { var c: [Any] = []; guard let path = CTFontCreatePathForGlyph(f, g[i], nil) else { continue }
    let x = p[i].x; func q(_ v: CGPoint) -> [Double] { [round(Double(v.x + x) * 10) / 10, round(Double(v.y) * 10) / 10] }
    path.applyWithBlock { e in let v = e.pointee.points
      switch e.pointee.type { case .moveToPoint: c.append(["M"] + q(v[0]) as [Any]); case .addLineToPoint: c.append(["L"] + q(v[0]) as [Any]); case .addQuadCurveToPoint: c.append(["Q"] + q(v[0]) + q(v[1]) as [Any]); case .addCurveToPoint: c.append(["C"] + q(v[0]) + q(v[1]) + q(v[2]) as [Any]); default: c.append(["Z"]) } }
    out.append(c) } }
print(String(data: try! JSONSerialization.data(withJSONObject: out), encoding: .utf8)!)
