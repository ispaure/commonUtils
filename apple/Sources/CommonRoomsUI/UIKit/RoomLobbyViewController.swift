//
//  RoomLobbyViewController.swift
//  CommonRoomsUI
//
//  The whole lobby in one screen for UIKit apps: it shows the join screen, the host's
//  room or the guest's waiting room as the lobby's state changes. Put it in a navigation
//  controller; `onDone` adds a Done button.
//
//  Legacy-safe: UIKit from iOS 12.
//

#if canImport(UIKit) && os(iOS)
import UIKit
#if canImport(CommonRooms)
import CommonRooms
#endif

open class RoomLobbyViewController: UIViewController
{
    public let lobby: RoomLobbyController
    private var qrStyle: RoomQRCodeStyle?
    /// Adds a Done button that calls this.
    public var onDone: (() -> Void)? { didSet { self.updateDoneButton() } }
    /// Passed to the join screen.
    public var showsHostButton = true
    public var joinTitle: String?

    private enum Screen: Equatable { case join, host, waiting }
    private var screen: Screen?
    private var child: UIViewController?
    private var observation: RoomObservation?

    public init(lobby: RoomLobbyController)
    {
        self.lobby = lobby
        super.init(nibName: nil, bundle: nil)
    }

    public convenience init(lobby: RoomLobbyController, qrStyle: RoomQRCodeStyle)
    {
        self.init(lobby: lobby)
        self.qrStyle = qrStyle
    }

    public required init?(coder: NSCoder) { fatalError("init(coder:) is not supported") }

    override open func viewDidLoad()
    {
        super.viewDidLoad()
        self.view.backgroundColor = RoomUIKit.groupedBackground
        self.updateDoneButton()
        self.observation = self.lobby.observe { [weak self] in self?.update() }
        self.update()
    }

    private func updateDoneButton()
    {
        self.navigationItem.rightBarButtonItem = self.onDone == nil ? nil
            : UIBarButtonItem(barButtonSystemItem: .done, target: self, action: #selector(self.done))
    }

    @objc private func done()
    {
        self.onDone?()
    }

    private func update()
    {
        let screen: Screen
        switch self.lobby.state
        {
        case .idle: screen = .join
        case .opening, .hosting: screen = .host
        case .connecting, .reconnecting, .joined: screen = .waiting
        }
        guard screen != self.screen else { return }
        self.screen = screen

        let next: UIViewController
        switch screen
        {
        case .join:
            let join = RoomJoinViewController(lobby: self.lobby)
            join.showsHostButton = self.showsHostButton
            next = join
            self.title = self.joinTitle ?? self.lobby.strings.nearbyRooms
        case .host:
            if let style = self.qrStyle { next = RoomHostViewController(lobby: self.lobby, qrStyle: style) }
            else { next = RoomHostViewController(lobby: self.lobby) }
            self.title = self.lobby.strings.yourRoom
        case .waiting:
            next = RoomWaitingViewController(lobby: self.lobby)
            self.title = nil
        }

        if let old = self.child
        {
            old.willMove(toParent: nil)
            old.view.removeFromSuperview()
            old.removeFromParent()
        }
        self.addChild(next)
        next.view.frame = self.view.bounds
        next.view.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        self.view.addSubview(next.view)
        next.didMove(toParent: self)
        self.child = next
    }
}
#endif
