//
//  RoomQRViews.swift
//  CommonRoomsUI
//
//  SwiftUI wrappers for the invite QR code and the scanner.
//
//  Modern only: compiled out with COMMONUTILS_LEGACY_IOS.
//

#if canImport(UIKit) && canImport(SwiftUI) && !COMMONUTILS_LEGACY_IOS
import SwiftUI
#if canImport(CommonRooms)
import CommonRooms
#endif

/// An invite's QR code on a plain or app-coloured tile.
@available(iOS 17.0, *)
public struct RoomQRCodeView: View
{
    public var invite: RoomInvite
    public var maxSide: CGFloat
    public var style: RoomQRCodeStyle?

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase

    public init(invite: RoomInvite, maxSide: CGFloat = 320, style: RoomQRCodeStyle? = nil)
    {
        self.invite = invite
        self.maxSide = maxSide
        self.style = style
    }

    public var body: some View {
        let tile = self.style.flatMap {
            RoomQRCode.styledTile(for: self.invite.scanURL.absoluteString, style: $0, animate: !self.reduceMotion)
        }
        let image = tile.map { UIImage(cgImage: $0.image) } ?? RoomQRCode.image(for: self.invite, style: self.style)
        if let image = image
        {
            Image(uiImage: image)
                .interpolation(.none)
                .resizable()
                .scaledToFit()
                .overlay(alignment: .topLeading) {
                    if !self.reduceMotion, let badge = tile?.animation
                    {
                        GeometryReader { geometry in
                            let region = badge.region
                            TimelineView(.animation(minimumInterval: 0.2, paused: self.scenePhase != .active)) { time in
                                let phase = Int(time.date.timeIntervalSinceReferenceDate * 5) % badge.frames.count
                                Image(decorative: badge.frames[phase], scale: 1)
                                    .interpolation(.none)
                                    .resizable()
                            }
                            .frame(width: region.width * geometry.size.width, height: region.height * geometry.size.height)
                            .position(x: region.midX * geometry.size.width, y: region.midY * geometry.size.height)
                        }
                        .accessibilityHidden(true)
                        .allowsHitTesting(false)
                    }
                }
                .frame(maxWidth: self.maxSide, maxHeight: self.maxSide)
                .accessibilityLabel(Text(self.invite.url.absoluteString))
        }
    }
}

/// The camera viewfinder; calls `onCode` once with the first code `accepts` takes.
@available(iOS 17.0, *)
public struct RoomQRScannerView: UIViewControllerRepresentable
{
    public var accepts: (String) -> Bool
    public var unavailableText: String
    public var onCode: (String) -> Void

    public init(accepts: @escaping (String) -> Bool = { _ in true }, unavailableText: String = RoomStrings.english.cameraUnavailable,
                onCode: @escaping (String) -> Void)
    {
        self.accepts = accepts
        self.unavailableText = unavailableText
        self.onCode = onCode
    }

    public func makeUIViewController(context: Context) -> RoomQRScannerViewController
    {
        let controller = RoomQRScannerViewController()
        self.update(controller)
        return controller
    }

    public func updateUIViewController(_ controller: RoomQRScannerViewController, context: Context)
    {
        self.update(controller)
    }

    private func update(_ controller: RoomQRScannerViewController)
    {
        controller.accepts = self.accepts
        controller.onCode = self.onCode
        controller.cameraUnavailableText = self.unavailableText
    }
}

@available(iOS 17.0, *)
extension View
{
    /// Presents the lobby's QR scanner while `model.isScanning`.
    public func roomScanner(_ model: RoomLobbyModel) -> some View
    {
        @Bindable var model = model
        return self.sheet(isPresented: $model.isScanning) {
            NavigationStack {
                RoomQRScannerView(accepts: { model.controller.isInvite($0) }, unavailableText: model.strings.cameraUnavailable) { code in
                    model.scanned(code)
                }
                .ignoresSafeArea()
                .navigationTitle(model.strings.scanTitle)
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button(model.strings.cancel) { model.isScanning = false }
                    }
                }
            }
        }
    }
}
#endif
