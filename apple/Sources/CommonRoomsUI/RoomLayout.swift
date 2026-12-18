//
//  RoomLayout.swift
//  CommonRoomsUI
//
//  The room screens adapt to the width they are given, not to the device: an iPhone, an
//  iPad in Split View, and each half of a foldable all get the layout that fits.
//
//  Legacy-safe: Foundation and CoreGraphics only.
//

import Foundation
import CoreGraphics

public enum RoomLayout
{
    /// From this width on, the host screen puts the QR code beside the player list.
    public static let sideBySideWidth: CGFloat = 600

    public static func isSideBySide(width: CGFloat) -> Bool
    {
        return width >= self.sideBySideWidth
    }

    /// A QR code size that scans from arm's length: big, but leaving room for the list.
    public static func qrSide(forWidth width: CGFloat, height: CGFloat) -> CGFloat
    {
        let sideBySide = self.isSideBySide(width: width)
        let fromWidth: CGFloat = sideBySide ? width * 0.42 : width - 64
        let fromHeight: CGFloat = sideBySide ? height - 160 : height * 0.45
        let side: CGFloat = min(fromWidth, fromHeight, 420)
        return max(160, side)
    }
}
