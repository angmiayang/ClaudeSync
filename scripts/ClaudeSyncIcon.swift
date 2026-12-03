// Renders AppIcon.iconset for ClaudeSync: two white windows swapping (rectangle.2.swap) on a warm
// terracotta squircle. Built the same way as the TeamsAwake icon (squircle plate, soft shadow,
// gradient, top highlight, white mark) and showing the same mark as the menu bar glyph.
//   ClaudeSyncIcon <output folder>    (default: AppIcon.iconset)
import AppKit
import ImageIO
import UniformTypeIdentifiers

func render(_ S: CGFloat) -> CGImage? {
    let px = Int(S)
    let cs = CGColorSpace(name: CGColorSpace.sRGB)!
    guard let ctx = CGContext(data: nil, width: px, height: px,
                              bitsPerComponent: 8, bytesPerRow: 0, space: cs,
                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
    else { return nil }
    ctx.setAllowsAntialiasing(true)
    ctx.interpolationQuality = .high

    // Squircle plate, inset like a standard macOS icon.
    let inset = S * 0.098
    let plate = CGRect(x: inset, y: inset, width: S - 2 * inset, height: S - 2 * inset)
    let radius = plate.width * 0.225
    let path = CGPath(roundedRect: plate, cornerWidth: radius, cornerHeight: radius, transform: nil)

    // Solid fill first, only to cast the shadow.
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -S * 0.012), blur: S * 0.022,
                  color: CGColor(srgbRed: 0, green: 0, blue: 0, alpha: 0.30))
    ctx.addPath(path)
    ctx.setFillColor(CGColor(srgbRed: 0.80, green: 0.42, blue: 0.29, alpha: 1))
    ctx.fillPath()
    ctx.restoreGState()

    // Warm terracotta gradient with a soft top highlight.
    ctx.saveGState()
    ctx.addPath(path)
    ctx.clip()
    let top = CGColor(srgbRed: 0.91, green: 0.55, blue: 0.40, alpha: 1)
    let bottom = CGColor(srgbRed: 0.74, green: 0.33, blue: 0.21, alpha: 1)
    let grad = CGGradient(colorsSpace: cs, colors: [top, bottom] as CFArray, locations: [0, 1])!
    ctx.drawLinearGradient(grad, start: CGPoint(x: 0, y: plate.maxY), end: CGPoint(x: 0, y: plate.minY), options: [])
    let hi = CGGradient(colorsSpace: cs,
                        colors: [CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 0.18),
                                 CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 0)] as CFArray,
                        locations: [0, 1])!
    ctx.drawLinearGradient(hi, start: CGPoint(x: 0, y: plate.maxY), end: CGPoint(x: 0, y: plate.midY), options: [])
    ctx.restoreGState()

    // The mark: two windows swapping, white, centred. The same symbol as the menu bar glyph.
    let G = plate.width * 0.60
    let cfg = NSImage.SymbolConfiguration(pointSize: G, weight: .semibold)
        .applying(NSImage.SymbolConfiguration(paletteColors: [.white]))
    guard let mark = NSImage(systemSymbolName: "rectangle.2.swap", accessibilityDescription: nil)?
        .withSymbolConfiguration(cfg) else { return nil }
    let k = G / max(mark.size.width, mark.size.height)
    let w = mark.size.width * k, h = mark.size.height * k
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: false)
    mark.draw(in: CGRect(x: plate.midX - w / 2, y: plate.midY - h / 2, width: w, height: h))
    NSGraphicsContext.restoreGraphicsState()

    return ctx.makeImage()
}

func write(_ img: CGImage, to url: URL) {
    guard let d = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil)
    else { fatalError("cannot write \(url.path)") }
    CGImageDestinationAddImage(d, img, nil)
    CGImageDestinationFinalize(d)
}

let outDir = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "AppIcon.iconset"
let set = URL(fileURLWithPath: outDir)
try? FileManager.default.createDirectory(at: set, withIntermediateDirectories: true)
let variants: [(String, CGFloat)] = [
    ("icon_16x16", 16), ("icon_16x16@2x", 32),
    ("icon_32x32", 32), ("icon_32x32@2x", 64),
    ("icon_128x128", 128), ("icon_128x128@2x", 256),
    ("icon_256x256", 256), ("icon_256x256@2x", 512),
    ("icon_512x512", 512), ("icon_512x512@2x", 1024),
]
for (name, size) in variants {
    guard let img = render(size) else { fatalError("render \(name)") }
    write(img, to: set.appendingPathComponent("\(name).png"))
}
print("iconset written: \(variants.count) images")
