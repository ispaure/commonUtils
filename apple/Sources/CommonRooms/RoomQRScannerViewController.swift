//
//  RoomQRScannerViewController.swift
//  CommonRooms
//
//  A camera viewfinder that reads QR codes. On devices with an ultra-wide camera that
//  focuses closer than the wide one, it uses that, so a code on another phone held close
//  to the lens stays sharp. Shows a message when camera access is off.
//
//  The app's Info.plist needs NSCameraUsageDescription.
//
//  Legacy-safe: AVCaptureMetadataOutput (iOS 7); the ultra-wide camera behind #available.
//

#if canImport(UIKit) && canImport(AVFoundation) && os(iOS)
import UIKit
import AVFoundation

open class RoomQRScannerViewController: UIViewController, AVCaptureMetadataOutputObjectsDelegate
{
    /// Called once on the main thread with the first accepted code.
    public var onCode: ((String) -> Void)?
    /// Which codes to accept (for example, invites of this app). Others are ignored.
    public var accepts: (String) -> Bool = { _ in true }
    /// Shown when the camera cannot be used.
    public var cameraUnavailableText = "Allow camera access in Settings to scan an invite."

    private let session = AVCaptureSession()
    private let sessionQueue = DispatchQueue(label: "commonUtils.rooms.scanner")
    private var previewLayer: AVCaptureVideoPreviewLayer?
    private var didFinish = false
    private let messageLabel = UILabel()

    public init()
    {
        super.init(nibName: nil, bundle: nil)
    }

    public required init?(coder: NSCoder)
    {
        super.init(coder: coder)
    }

    override open func viewDidLoad()
    {
        super.viewDidLoad()
        self.view.backgroundColor = .black

        let preview = AVCaptureVideoPreviewLayer(session: self.session)
        preview.videoGravity = .resizeAspectFill
        self.view.layer.addSublayer(preview)
        self.previewLayer = preview

        self.messageLabel.textColor = .white
        self.messageLabel.textAlignment = .center
        self.messageLabel.numberOfLines = 0
        self.messageLabel.font = UIFont.preferredFont(forTextStyle: .body)
        self.messageLabel.isHidden = true
        self.messageLabel.translatesAutoresizingMaskIntoConstraints = false
        self.view.addSubview(self.messageLabel)
        NSLayoutConstraint.activate([
            self.messageLabel.centerYAnchor.constraint(equalTo: self.view.centerYAnchor),
            self.messageLabel.leadingAnchor.constraint(equalTo: self.view.layoutMarginsGuide.leadingAnchor),
            self.messageLabel.trailingAnchor.constraint(equalTo: self.view.layoutMarginsGuide.trailingAnchor),
        ])

        AVCaptureDevice.requestAccess(for: .video) { [weak self] granted in
            guard let self = self else { return }
            if granted
            {
                self.sessionQueue.async { self.configure() }
            }
            else
            {
                DispatchQueue.main.async { self.showUnavailable() }
            }
        }
    }

    override open func viewDidLayoutSubviews()
    {
        super.viewDidLayoutSubviews()
        self.previewLayer?.frame = self.view.bounds
    }

    override open func viewWillAppear(_ animated: Bool)
    {
        super.viewWillAppear(animated)
        self.sessionQueue.async {
            if !self.session.inputs.isEmpty && !self.session.isRunning { self.session.startRunning() }
        }
    }

    override open func viewWillDisappear(_ animated: Bool)
    {
        super.viewWillDisappear(animated)
        self.sessionQueue.async { self.session.stopRunning() }
    }

    /// Accept another code (after the app turned the first one down).
    public func scanAgain()
    {
        self.didFinish = false
    }

    private func showUnavailable()
    {
        self.messageLabel.text = self.cameraUnavailableText
        self.messageLabel.isHidden = false
    }

    private func camera() -> AVCaptureDevice?
    {
        let wide = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back)
        // minimumFocusDistance (iOS 15) tells which lens focuses closer.
        if #available(iOS 15.0, *)
        {
            if let close = AVCaptureDevice.default(.builtInUltraWideCamera, for: .video, position: .back),
               close.isFocusModeSupported(.continuousAutoFocus), close.minimumFocusDistance > 0
            {
                if let wide = wide, wide.minimumFocusDistance > 0, wide.minimumFocusDistance <= close.minimumFocusDistance
                {
                    return wide
                }
                return close
            }
        }
        return wide ?? AVCaptureDevice.default(for: .video)
    }

    private func configure()
    {
        guard let device = self.camera(), let input = try? AVCaptureDeviceInput(device: device), self.session.canAddInput(input) else {
            DispatchQueue.main.async { self.showUnavailable() }
            return
        }

        self.session.beginConfiguration()
        self.session.addInput(input)
        let output = AVCaptureMetadataOutput()
        if self.session.canAddOutput(output)
        {
            self.session.addOutput(output)
            output.setMetadataObjectsDelegate(self, queue: .main)
            if output.availableMetadataObjectTypes.contains(.qr) { output.metadataObjectTypes = [.qr] }
        }
        self.session.commitConfiguration()

        if (try? device.lockForConfiguration()) != nil
        {
            if device.isFocusModeSupported(.continuousAutoFocus) { device.focusMode = .continuousAutoFocus }
            if device.isAutoFocusRangeRestrictionSupported { device.autoFocusRangeRestriction = .near }
            device.unlockForConfiguration()
        }
        self.session.startRunning()
    }

    public func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput metadataObjects: [AVMetadataObject], from connection: AVCaptureConnection)
    {
        guard !self.didFinish else { return }
        for object in metadataObjects
        {
            guard let code = (object as? AVMetadataMachineReadableCodeObject)?.stringValue, self.accepts(code) else { continue }
            self.didFinish = true
            UINotificationFeedbackGenerator().notificationOccurred(.success)
            self.onCode?(code)
            return
        }
    }
}
#endif
