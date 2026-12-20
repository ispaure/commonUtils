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
public struct RoomQRCodeStyle: Equatable, Sendable
{
    public let ink: UInt32
    public let finder: UInt32
    public let paper: UInt32

    public init(ink: UInt32, finder: UInt32, paper: UInt32)
    {
        self.ink = ink
        self.finder = finder
        self.paper = paper
    }

    public var paperColor: CGColor { Self.color(self.paper) }
    public var finderColor: CGColor { Self.color(self.finder) }

    fileprivate static let colorSpace = CGColorSpace(name: CGColorSpace.sRGB)!

    private static func color(_ rgb: UInt32) -> CGColor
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

public enum RoomQRCode
{
    private static let context = CIContext()

    /// The QR code for `text` as a black-on-white bitmap. Correction level M survives a
    /// glare-y phone screen and keeps an invite link small enough for a quick scan.
    public static func cgImage(for text: String, scale: CGFloat = 10, correctionLevel: String = "M") -> CGImage?
    {
        guard let output = self.symbol(text, correctionLevel: correctionLevel) else { return nil }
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

    /// Draw a high-contrast tile around the original matrix, with a five-module quiet zone.
    public static func cgImage(for text: String, style: RoomQRCodeStyle) -> CGImage?
    {
        guard let symbol = self.symbol(text, correctionLevel: "M"),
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
        let last = modules - 7
        let scale = 12
        let border = 5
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

        let gradient = (0..<modules).map { style.moduleColor(CGFloat($0) / CGFloat(modules - 1)) }
        for y in 0..<modules
        {
            for x in 0..<modules where dark(x + inset, y + inset)
            {
                if (x < 7 && (y < 7 || y >= last)) || (y < 7 && x >= last) { continue }
                paint(x, y, radius: x == 6 || y == 6 ? 0 : 0.28, color: gradient[x])
            }
        }
        let finder = style.finderColor
        for (x, y) in [(0, 0), (last, 0), (0, last)]
        {
            paint(x, y, side: 7, radius: 1.20, color: finder)
            paint(x + 1, y + 1, side: 5, radius: 0.80, color: style.paperColor)
            paint(x + 2, y + 2, side: 3, radius: 0.55, color: finder)
        }
        return tile.makeImage()
    }

    #if canImport(UIKit)
    /// The QR code for `text`. Show it with interpolation off (SwiftUI `.interpolation(.none)`,
    /// UIKit `layer.magnificationFilter = .nearest`).
    public static func image(for text: String, scale: CGFloat = 10) -> UIImage?
    {
        guard let image = self.cgImage(for: text, scale: scale) else { return nil }
        return UIImage(cgImage: image)
    }

    /// The invite's link as a QR code.
    public static func image(for invite: RoomInvite, scale: CGFloat = 10, style: RoomQRCodeStyle? = nil) -> UIImage?
    {
        if let style = style, let image = self.cgImage(for: invite.url.absoluteString, style: style)
        {
            return UIImage(cgImage: image)
        }
        return self.image(for: invite.url.absoluteString, scale: scale)
    }
    #endif
}
