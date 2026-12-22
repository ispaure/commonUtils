//
//  RoomHostViewController.swift
//  CommonRoomsUI
//
//  The host's room: the invite QR code (big enough to scan across a table), its address,
//  a Share button, the players with Remove, and Start. Wide windows put the code beside
//  the players; narrow ones stack them.
//
//  Legacy-safe: UIKit from iOS 12.
//

#if canImport(UIKit) && os(iOS)
import UIKit
#if canImport(CommonRooms)
import CommonRooms
#endif

open class RoomHostViewController: UIViewController
{
    public let lobby: RoomLobbyController
    private var qrStyle: RoomQRCodeStyle?
    private var observation: RoomObservation?

    private let qrView = RoomUIKit.qrImageView()
    private let hintLabel = RoomUIKit.label(nil, style: .footnote, color: RoomUIKit.secondaryLabel, alignment: .center)
    private let addressLabel = UILabel()
    private let spinner = RoomUIKit.spinner()
    private var shareButton: UIButton!
    private let playersHeader = RoomUIKit.label(nil, style: .headline)
    private let playersHolder = UIStackView()
    private var startButton: UIButton!
    private var closeButton: UIButton!
    private var columns: UIStackView!
    private var qrSide: NSLayoutConstraint!
    private var shownInvite: RoomInvite?
    private var qrAnimation: RoomQRAnimation?
    private let qrBadge = UIImageView()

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
        let strings = self.lobby.strings
        self.title = strings.yourRoom
        self.view.backgroundColor = RoomUIKit.groupedBackground

        self.addressLabel.font = UIFont.monospacedDigitSystemFont(ofSize: UIFont.preferredFont(forTextStyle: .footnote).pointSize, weight: .regular)
        self.addressLabel.textColor = RoomUIKit.secondaryLabel
        self.addressLabel.textAlignment = .center
        self.shareButton = RoomUIKit.button(strings.shareInvite, target: self, action: #selector(self.share(_:)))
        self.startButton = RoomUIKit.button(strings.start, target: self, action: #selector(self.start), prominent: true)
        self.closeButton = RoomUIKit.button(strings.closeRoom, target: self, action: #selector(self.close), destructive: true)

        self.qrSide = self.qrView.widthAnchor.constraint(equalToConstant: 260)
        NSLayoutConstraint.activate([self.qrSide, self.qrView.heightAnchor.constraint(equalTo: self.qrView.widthAnchor)])
        let codeColumn = RoomUIKit.stack([self.spinner, self.qrView, self.hintLabel, self.addressLabel, self.shareButton], alignment: .center)
        self.playersHolder.axis = .vertical
        let playersColumn = RoomUIKit.stack([self.playersHeader, self.playersHolder, self.startButton, self.closeButton])

        self.columns = RoomUIKit.stack([codeColumn, playersColumn], spacing: 24, alignment: .top)
        _ = RoomUIKit.embedScrolling(self.columns, in: self.view)

        self.qrBadge.isUserInteractionEnabled = false
        self.qrBadge.accessibilityElementsHidden = true
        self.qrBadge.layer.magnificationFilter = .nearest
        self.qrView.addSubview(self.qrBadge)
        NotificationCenter.default.addObserver(self, selector: #selector(self.updateBadgeAnimation),
                                               name: UIAccessibility.reduceMotionStatusDidChangeNotification, object: nil)
        self.observation = self.lobby.observe { [weak self] in self?.refresh() }
        self.refresh()
    }

    override open func viewWillLayoutSubviews()
    {
        super.viewWillLayoutSubviews()
        let size = self.view.bounds.size
        let sideBySide = RoomLayout.isSideBySide(width: size.width)
        self.columns.axis = sideBySide ? .horizontal : .vertical
        self.columns.alignment = sideBySide ? .top : .fill
        self.columns.distribution = sideBySide ? .fillEqually : .fill
        self.qrSide.constant = RoomLayout.qrSide(forWidth: size.width, height: size.height)
    }

    override open func viewDidLayoutSubviews()
    {
        super.viewDidLayoutSubviews()
        if let region = self.qrAnimation?.region
        {
            self.qrBadge.frame = region.applying(CGAffineTransform(scaleX: self.qrView.bounds.width,
                                                                  y: self.qrView.bounds.height))
        }
    }

    override open func viewDidAppear(_ animated: Bool)
    {
        super.viewDidAppear(animated)
        self.updateBadgeAnimation()
    }

    override open func viewWillDisappear(_ animated: Bool)
    {
        super.viewWillDisappear(animated)
        self.qrBadge.stopAnimating()
    }

    @objc private func updateBadgeAnimation()
    {
        let animate = self.isViewLoaded && self.view.window != nil && !self.qrView.isHidden
            && !UIAccessibility.isReduceMotionEnabled && self.qrAnimation != nil
        self.qrBadge.isHidden = !animate
        if animate
        {
            if !self.qrBadge.isAnimating { self.qrBadge.startAnimating() }
        }
        else { self.qrBadge.stopAnimating() }
    }

    private func refresh()
    {
        let strings = self.lobby.strings
        let invite = self.lobby.invite
        if let invite = invite, invite != self.shownInvite
        {
            self.shownInvite = invite
            let tile = self.qrStyle.flatMap { RoomQRCode.styledTile(for: invite.scanURL.absoluteString, style: $0) }
            self.qrView.image = tile.map { UIImage(cgImage: $0.image) } ?? RoomQRCode.image(for: invite, style: self.qrStyle)
            self.qrBadge.stopAnimating()
            self.qrAnimation = tile?.animation
            self.qrBadge.animationImages = self.qrAnimation?.frames.map { UIImage(cgImage: $0) }
            self.qrBadge.animationDuration = 1.6
            self.view.setNeedsLayout()
            self.qrView.accessibilityLabel = invite.url.absoluteString
            self.addressLabel.text = "\(invite.host):\(invite.port)"
        }
        self.qrView.isHidden = invite == nil
        self.updateBadgeAnimation()
        self.shareButton.isHidden = invite == nil
        self.addressLabel.isHidden = invite == nil
        if self.lobby.state == .opening { self.spinner.startAnimating() } else { self.spinner.stopAnimating() }
        self.hintLabel.text = self.lobby.state == .opening ? strings.opening : (invite == nil ? strings.noNetwork : strings.scanHint)

        let players = self.lobby.players
        let most = self.lobby.roster?.maxPlayers ?? self.lobby.configuration.maxPlayers
        self.playersHeader.text = "\(strings.players) · \(strings.playerCount(players.count, most))"
        for view in self.playersHolder.arrangedSubviews { view.removeFromSuperview() }
        let rows = players.map { player -> UIView in
            var remove: UIButton?
            if !player.isHost
            {
                let button = UIButton(type: .system)
                button.setTitle(strings.remove, for: .normal)
                button.setTitleColor(.red, for: .normal)
                button.tag = player.seat
                button.accessibilityLabel = "\(strings.remove) \(player.name)"
                button.addTarget(self, action: #selector(self.remove(_:)), for: .touchUpInside)
                remove = button
            }
            return RoomUIKit.playerRow(player, strings: strings, isSelf: player.isHost, button: remove)
        }
        self.playersHolder.addArrangedSubview(RoomUIKit.panel(rows))
        let inLobby = (self.lobby.roster?.phase ?? .lobby) == .lobby
        self.startButton.isHidden = !inLobby
        self.startButton.isEnabled = self.lobby.canStart
        self.startButton.alpha = self.lobby.canStart ? 1 : 0.5
        self.startButton.setTitle(self.lobby.canStart ? strings.start : strings.waitingForPlayers, for: .normal)
    }

    @objc private func share(_ sender: UIButton)
    {
        guard let invite = self.lobby.invite else { return }
        let sheet = UIActivityViewController(activityItems: [invite.url], applicationActivities: nil)
        sheet.popoverPresentationController?.sourceView = sender
        sheet.popoverPresentationController?.sourceRect = sender.bounds
        self.present(sheet, animated: true)
    }

    @objc private func remove(_ sender: UIButton)
    {
        self.lobby.kick(seat: sender.tag)
    }

    @objc private func start()
    {
        self.lobby.startGame()
    }

    @objc private func close()
    {
        self.lobby.leave()
    }
}
#endif
