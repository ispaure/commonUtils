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

public enum RoomQRCode
{
    /// The QR code for `text` as a black-on-white bitmap. Correction level M survives a
    /// glare-y phone screen and keeps an invite link small enough for a quick scan.
    public static func cgImage(for text: String, scale: CGFloat = 10, correctionLevel: String = "M") -> CGImage?
    {
        guard let filter = CIFilter(name: "CIQRCodeGenerator") else { return nil }
        filter.setValue(Data(text.utf8), forKey: "inputMessage")
        filter.setValue(correctionLevel, forKey: "inputCorrectionLevel")
        guard let output = filter.outputImage else { return nil }
        let scaled = output.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        return CIContext(options: [CIContextOption.useSoftwareRenderer: false]).createCGImage(scaled, from: scaled.extent)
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
    public static func image(for invite: RoomInvite, scale: CGFloat = 10) -> UIImage?
    {
        return self.image(for: invite.url.absoluteString, scale: scale)
    }
    #endif
}
