//
//  RoomQRCode.swift
//  CommonRooms
//
//  Draws an invite as a crisp QR code: one image pixel per module times `scale`, ready to
//  be shown without smoothing.
//
//  Legacy-safe: CIFilter(name: "CIQRCodeGenerator"), not CIFilterBuiltins.
//

import Foundation
import CoreImage
#if canImport(UIKit)
import UIKit
#endif

/// Opaque RGB colours for a rounded invitation tile. Choose inks with strong contrast
/// against the paper, which also fills the quiet zone around the symbol.
public struct RoomQRCodeStyle: Sendable
{
    public let ink: UInt32
    public let finder: UInt32
    public let paper: UInt32
    public let cornerInks: [UInt32]
    public let badge: RoomQRBadge?
    fileprivate let inkAt: (@Sendable (Double, Double) -> UInt32)?

    public init(ink: UInt32, finder: UInt32, paper: UInt32, cornerInks: [UInt32] = [],
                badge: RoomQRBadge? = nil, inkAt: (@Sendable (Double, Double) -> UInt32)? = nil)
    {
        self.ink = ink
        self.finder = finder
        self.paper = paper
        self.cornerInks = cornerInks
        self.badge = badge
        self.inkAt = inkAt
    }

    public var paperColor: CGColor { Self.color(self.paper) }
    public var finderColor: CGColor { Self.color(self.finder) }

    fileprivate static let colorSpace = CGColorSpace(name: CGColorSpace.sRGB)!

    fileprivate static func color(_ rgb: UInt32) -> CGColor
    {
        CGColor(colorSpace: self.colorSpace, components: [channel(rgb, shift: 16), channel(rgb, shift: 8),
                                                         channel(rgb, shift: 0), 1])!
    }

    private static func channel(_ rgb: UInt32, shift: UInt32) -> CGFloat
    {
        CGFloat((rgb >> shift) & 0xff) / 255
    }

    fileprivate func moduleColor(_ fraction: CGFloat) -> CGColor
    {
        func blend(_ shift: UInt32) -> CGFloat
        {
            let start = Self.channel(self.ink, shift: shift)
            return start + (Self.channel(self.finder, shift: shift) - start) * fraction
        }
        return CGColor(colorSpace: Self.colorSpace, components: [blend(16), blend(8), blend(0), 1])!
    }
}

/// An original mark drawn inside a small medallion. Rows use '#' for ink, '+' for
/// accent and spaces for the medallion's ground. Artwork is kept inside data cells.
public struct RoomQRBadge: Sendable
{
    public let rows: [String]
    public let paper: UInt32
    public let ink: UInt32
    public let accent: UInt32

    public init(rows: [String], paper: UInt32, ink: UInt32, accent: UInt32)
    {
        precondition(!rows.isEmpty && rows.allSatisfy { $0.count == rows.count }, "A QR badge is a square grid.")
        self.rows = rows
        self.paper = paper
        self.ink = ink
        self.accent = accent
    }
}

/// Badge-only frames aligned to their normalized rectangle inside the QR tile.
public struct RoomQRAnimation
{
    public let region: CGRect
    public let frames: [CGImage]
}

public enum RoomQRCode
{
    private static let context = CIContext()
    private static let quietZone = 4

    /// The QR code for `text` as a black-on-white bitmap. Correction level M survives a
    /// glare-y phone screen and keeps an invite link small enough for a quick scan.
    public static func cgImage(for text: String, scale: CGFloat = 10, correctionLevel: String = "M") -> CGImage?
    {
        guard let output = self.symbol(text, correctionLevel: correctionLevel) else { return nil }
        return self.bitmap(output, scale: scale)
    }

    private static func bitmap(_ output: CIImage, scale: CGFloat) -> CGImage?
    {
        let scaled = output.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        return self.context.createCGImage(scaled, from: scaled.extent)
    }

    private static func symbol(_ text: String, correctionLevel: String) -> CIImage?
    {
        guard let filter = CIFilter(name: "CIQRCodeGenerator") else { return nil }
        filter.setValue(Data(text.utf8), forKey: "inputMessage")
        filter.setValue(correctionLevel, forKey: "inputCorrectionLevel")
        return filter.outputImage
    }

    /// Draw a high-contrast tile around the original matrix, with a four-module quiet zone.
    public static func cgImage(for text: String, style: RoomQRCodeStyle) -> CGImage?
    {
        self.styledTile(for: text, style: style, animate: false)?.image
    }

    /// Render the tile once and keep animation restricted to the badge's footprint.
    public static func styledTile(for text: String, style: RoomQRCodeStyle, animate: Bool = true)
        -> (image: CGImage, animation: RoomQRAnimation?)?
    {
        guard let symbol = self.symbol(text, correctionLevel: style.badge == nil ? "M" : "Q"),
              let bitmap = self.context.createCGImage(symbol, from: symbol.extent) else { return nil }
        let side = bitmap.width
        guard side >= 21, side == bitmap.height else { return nil }

        // A grayscale buffer makes the original matrix independent of Core Image's pixel format.
        guard let matrix = CGContext(data: nil, width: side, height: side, bitsPerComponent: 8,
                                     bytesPerRow: 0, space: CGColorSpaceCreateDeviceGray(),
                                     bitmapInfo: CGImageAlphaInfo.none.rawValue),
              let pixels = matrix.data?.assumingMemoryBound(to: UInt8.self) else { return nil }
        matrix.setFillColor(gray: 1, alpha: 1)
        matrix.fill(CGRect(x: 0, y: 0, width: side, height: side))
        matrix.interpolationQuality = .none
        matrix.draw(bitmap, in: CGRect(x: 0, y: 0, width: side, height: side))

        // Core Image supplies a one-module white edge. Find the first finder mark
        // so the output always has exactly the intended quiet zone.
        func dark(_ x: Int, _ y: Int) -> Bool { pixels[y * matrix.bytesPerRow + x] < 128 }
        guard let inset = (0...4).first(where: { dark($0, $0) }) else { return nil }
        let modules = side - 2 * inset
        func module(_ x: Int, _ y: Int) -> Bool
        {
            (0..<modules).contains(x) && (0..<modules).contains(y) && dark(x + inset, y + inset)
        }
        let alignment = self.alignmentCenters(modules: modules)
        let last = modules - 7
        let scale = 12
        let border = self.quietZone
        let edge = (modules + 2 * border) * scale
        guard let tile = CGContext(data: nil, width: edge, height: edge, bitsPerComponent: 8,
                                   bytesPerRow: 0, space: RoomQRCodeStyle.colorSpace,
                                   bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return nil }
        tile.setFillColor(style.paperColor)
        tile.fill(CGRect(x: 0, y: 0, width: edge, height: edge))
        tile.translateBy(x: 0, y: CGFloat(edge))
        tile.scaleBy(x: CGFloat(scale), y: -CGFloat(scale))
        tile.translateBy(x: CGFloat(border), y: CGFloat(border))

        func paint(_ x: Int, _ y: Int, side: Int = 1, radius: CGFloat, color: CGColor)
        {
            let rect = CGRect(x: x, y: y, width: side, height: side)
            tile.setFillColor(color)
            if radius == 0 { tile.fill(rect) }
            else
            {
                tile.addPath(CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil))
                tile.fillPath()
            }
        }

        func paintJoinedModule(_ x: Int, _ y: Int, color: CGColor)
        {
            // Round only corners with two light neighbors. Adjoining modules share a complete edge.
            let west = !module(x - 1, y), east = !module(x + 1, y)
            let north = !module(x, y - 1), south = !module(x, y + 1)
            let nw = north && west ? 0.31 : 0
            let ne = north && east ? 0.31 : 0
            let se = south && east ? 0.31 : 0
            let sw = south && west ? 0.31 : 0
            let left = CGFloat(x), top = CGFloat(y), right = left + 1, bottom = top + 1
            let path = CGMutablePath()
            path.move(to: CGPoint(x: left + nw, y: top))
            path.addLine(to: CGPoint(x: right - ne, y: top))
            path.addQuadCurve(to: CGPoint(x: right, y: top + ne), control: CGPoint(x: right, y: top))
            path.addLine(to: CGPoint(x: right, y: bottom - se))
            path.addQuadCurve(to: CGPoint(x: right - se, y: bottom), control: CGPoint(x: right, y: bottom))
            path.addLine(to: CGPoint(x: left + sw, y: bottom))
            path.addQuadCurve(to: CGPoint(x: left, y: bottom - sw), control: CGPoint(x: left, y: bottom))
            path.addLine(to: CGPoint(x: left, y: top + nw))
            path.addQuadCurve(to: CGPoint(x: left + nw, y: top), control: CGPoint(x: left, y: top))
            path.closeSubpath()
            tile.setFillColor(color)
            tile.addPath(path)
            tile.fillPath()
        }

        let span = Double(modules - 1)
        let gradient = (0..<modules).map { style.moduleColor(CGFloat($0) / CGFloat(span)) }
        var inks: [UInt32: CGColor] = [:]
        for y in 0..<modules
        {
            for x in 0..<modules where dark(x + inset, y + inset)
            {
                if (x < 7 && (y < 7 || y >= last)) || (y < 7 && x >= last) { continue }
                let color: CGColor
                if let rgb = style.inkAt?(Double(x) / span, Double(y) / span)
                {
                    if let cached = inks[rgb] { color = cached }
                    else
                    {
                        color = RoomQRCodeStyle.color(rgb)
                        inks[rgb] = color
                    }
                }
                else { color = gradient[x] }
                let alignmentMark = alignment.contains { abs($0 - x) <= 2 }
                    && alignment.contains { abs($0 - y) <= 2 }
                if x == 6 || y == 6 || alignmentMark { paint(x, y, radius: 0, color: color) }
                else { paintJoinedModule(x, y, color: color) }
            }
        }
        for (corner, origin) in [(0, 0), (last, 0), (0, last)].enumerated()
        {
            let (x, y) = origin
            let finder = corner < style.cornerInks.count ? RoomQRCodeStyle.color(style.cornerInks[corner]) : style.finderColor
            paint(x, y, side: 7, radius: 1.70, color: finder)
            paint(x + 1, y + 1, side: 5, radius: 1.22, color: style.paperColor)
            paint(x + 2, y + 2, side: 3, radius: 0.80, color: finder)
        }
        guard let badge = style.badge, let region = self.badgeRegion(modules: modules, alignment: alignment)
        else { return tile.makeImage().map { ($0, nil) } }
        self.draw(badge, in: region, on: tile, quietInk: style.paperColor)
        let animation = animate ? self.badgeAnimation(badge, region: region, scale: scale, border: border,
                                                       edge: edge, paper: style.paperColor) : nil
        return tile.makeImage().map { ($0, animation) }
    }

    private static func alignmentCenters(modules: Int) -> [Int]
    {
        let version = (modules - 17) / 4
        let count = version / 7 + 2
        let step = version == 32 ? 26 : (4 * version + 2 * count + 1) / (2 * count - 2) * 2
        return version == 1 ? [] : [6] + (0..<(count - 1)).map { modules - 7 - $0 * step }
    }

    /// A central clear area for the mark, avoiding the QR version's alignment marks.
    private static func badgeRegion(modules: Int, alignment: [Int]) -> CGRect?
    {
        // Prefer a smaller centred badge to moving a large badge across the code.
        for distance in 0...8
        {
            let offsets = distance == 0 ? [(0, 0)] : [(0, -distance), (-distance, 0), (distance, 0), (0, distance)]
            for size in [9, 7]
            {
                let origin = (modules - size) / 2
                for (dx, dy) in offsets
                {
                    let x = origin + dx
                    let y = origin + dy
                    if min(x, y) < 9 || max(x, y) + size > modules - 8 { continue }
                    let hitsX = alignment.contains { $0 + 2 >= x && $0 - 2 < x + size }
                    let hitsY = alignment.contains { $0 + 2 >= y && $0 - 2 < y + size }
                    if !hitsX || !hitsY { return CGRect(x: x, y: y, width: size, height: size) }
                }
            }
        }
        return nil
    }

    private static func badgeAnimation(_ badge: RoomQRBadge, region: CGRect, scale: Int, border: Int,
                                       edge: Int, paper: CGColor) -> RoomQRAnimation?
    {
        let size = Int(region.width) * scale
        let origin = CGRect(x: 0, y: 0, width: region.width, height: region.height)
        let frames = (0..<8).compactMap { phase -> CGImage? in
            guard let image = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8,
                                        bytesPerRow: 0, space: RoomQRCodeStyle.colorSpace,
                                        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
            image.translateBy(x: 0, y: CGFloat(size))
            image.scaleBy(x: CGFloat(scale), y: -CGFloat(scale))
            self.draw(badge, in: origin, on: image, quietInk: paper, phase: phase)
            return image.makeImage()
        }
        let ratio = CGFloat(scale) / CGFloat(edge)
        let normalizedRegion = region.offsetBy(dx: CGFloat(border), dy: CGFloat(border))
            .applying(CGAffineTransform(scaleX: ratio, y: ratio))
        return frames.count == 8 ? RoomQRAnimation(region: normalizedRegion, frames: frames) : nil
    }

    private static func draw(_ badge: RoomQRBadge, in region: CGRect, on context: CGContext, quietInk: CGColor,
                             phase: Int? = nil)
    {
        context.setFillColor(quietInk)
        context.fillEllipse(in: region)
        let disc = region.insetBy(dx: 0.75, dy: 0.75)
        context.setFillColor(RoomQRCodeStyle.color(badge.paper))
        context.fillEllipse(in: disc)
        let mark = region.insetBy(dx: region.width * 0.203, dy: region.height * 0.203)
        let unit = mark.width / CGFloat(badge.rows.count)
        let ink = RoomQRCodeStyle.color(badge.ink)
        let accent = RoomQRCodeStyle.color(badge.accent)
        for (y, row) in badge.rows.enumerated()
        {
            for (x, cell) in row.enumerated() where cell == "#" || cell == "+"
            {
                let color = cell == "#" ? ink : accent
                let distance = phase.map { (x + y - $0 + 8) % 8 }
                let glow = distance == 0 ? 0.52 : distance == 1 ? 0.20 : 0
                if glow > 0, let channels = color.components
                {
                    context.setFillColor(CGColor(colorSpace: RoomQRCodeStyle.colorSpace,
                                                 components: channels.prefix(3).map { $0 + (1 - $0) * glow } + [1]) ?? color)
                }
                else { context.setFillColor(color) }
                let rect = CGRect(x: mark.minX + CGFloat(x) * unit, y: mark.minY + CGFloat(y) * unit,
                                  width: unit, height: unit)
                context.fill(rect)
            }
        }
    }

    #if canImport(UIKit)
    /// The QR code for `text`. Show it with interpolation off (SwiftUI `.interpolation(.none)`,
    /// UIKit `layer.magnificationFilter = .nearest`).
    public static func image(for text: String, scale: CGFloat = 10) -> UIImage?
    {
        guard let image = self.cgImage(for: text, scale: scale) else { return nil }
        return UIImage(cgImage: image)
    }

    /// The invite's link with its quiet zone built into the image.
    public static func image(for invite: RoomInvite, scale: CGFloat = 10, style: RoomQRCodeStyle? = nil) -> UIImage?
    {
        let text = (style == nil ? invite.url : invite.scanURL).absoluteString
        if let style = style, let image = self.cgImage(for: text, style: style)
        {
            return UIImage(cgImage: image)
        }
        guard let output = self.symbol(text, correctionLevel: "M") else { return nil }
        // Core Image already supplies one blank module on each edge.
        let padding = CGFloat(self.quietZone - 1)
        let extent = output.extent.insetBy(dx: -padding, dy: -padding)
        let paper = CIImage(color: CIColor(red: 1, green: 1, blue: 1)).cropped(to: extent)
        guard let image = self.bitmap(output.composited(over: paper), scale: scale) else { return nil }
        return UIImage(cgImage: image)
    }
    #endif
}
