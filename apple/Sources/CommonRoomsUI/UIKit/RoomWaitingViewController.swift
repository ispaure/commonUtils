//
//  RoomWaitingViewController.swift
//  CommonRoomsUI
//
//  A guest between choosing a room and playing: reaching the room (with Cancel), winning
//  its seat back after a drop, or seated in the waiting room until the host starts.
//
//  Legacy-safe: UIKit from iOS 12.
//

#if canImport(UIKit) && os(iOS)
import UIKit
#if canImport(CommonRooms)
import CommonRooms
#endif

open class RoomWaitingViewController: UIViewController
{
    public let lobby: RoomLobbyController
    private var observation: RoomObservation?
    private let spinner = RoomUIKit.spinner()
    private let messageLabel = RoomUIKit.label(nil, style: .headline, alignment: .center)
    private let roomLabel = RoomUIKit.label(nil, style: .title2, weight: .bold, alignment: .center)
    private let playersHolder = UIStackView()
    private var leaveButton: UIButton!

    public init(lobby: RoomLobbyController)
    {
        self.lobby = lobby
        super.init(nibName: nil, bundle: nil)
    }

    public required init?(coder: NSCoder) { fatalError("init(coder:) is not supported") }

    override open func viewDidLoad()
    {
        super.viewDidLoad()
        self.view.backgroundColor = RoomUIKit.groupedBackground
        self.playersHolder.axis = .vertical
        self.leaveButton = RoomUIKit.button(self.lobby.strings.leave, target: self, action: #selector(self.leave), destructive: true)
        let content = RoomUIKit.stack([self.roomLabel, self.spinner, self.messageLabel, self.playersHolder, self.leaveButton], spacing: 16)
        _ = RoomUIKit.embedScrolling(content, in: self.view, maxWidth: 560)
        self.observation = self.lobby.observe { [weak self] in self?.refresh() }
        self.refresh()
    }

    private func refresh()
    {
        let strings = self.lobby.strings
        for view in self.playersHolder.arrangedSubviews { view.removeFromSuperview() }
        switch self.lobby.state
        {
        case .opening:
            self.show(message: strings.opening, busy: true, button: strings.cancel)
        case .connecting(let label):
            self.show(message: strings.joining(label), busy: true, button: strings.cancel)
        case .reconnecting(let label):
            self.show(message: strings.reconnecting(label), busy: true, button: strings.leave)
        case .joined:
            let playing = self.lobby.roster?.phase != .lobby
            self.show(message: playing ? nil : strings.waitingForHost, busy: !playing, button: strings.leave)
            let rows = self.lobby.players.map {
                RoomUIKit.playerRow($0, strings: strings, isSelf: $0.seat == self.lobby.seat, button: nil)
            }
            self.playersHolder.addArrangedSubview(RoomUIKit.panel(rows))
        case .idle, .hosting:
            self.show(message: nil, busy: false, button: strings.leave)
        }
        self.roomLabel.text = self.lobby.roster?.name
        self.roomLabel.isHidden = self.lobby.roster == nil
    }

    private func show(message: String?, busy: Bool, button: String)
    {
        self.messageLabel.text = message
        self.messageLabel.isHidden = message == nil
        if busy { self.spinner.startAnimating() } else { self.spinner.stopAnimating() }
        self.leaveButton.setTitle(button, for: .normal)
    }

    @objc private func leave()
    {
        self.lobby.leave()
    }
}
#endif
