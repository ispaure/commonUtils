//
//  RoomLobbyViews.swift
//  CommonRoomsUI
//
//  The lobby's SwiftUI screens. Each comes as List sections, so an app can put its own
//  sections around them (artwork, game settings), and as a whole screen, RoomLobbyView.
//  Layouts follow the width they get (iPhone, iPad, Split View, each side of a foldable).
//
//  Modern only (iOS 17): compiled out with COMMONUTILS_LEGACY_IOS.
//

#if canImport(UIKit) && canImport(SwiftUI) && !COMMONUTILS_LEGACY_IOS
import SwiftUI
#if canImport(CommonRooms)
import CommonRooms
#endif

// MARK: - Choosing

/// Name, Host a Room, nearby rooms, and joining by QR code, paste or address.
@available(iOS 17.0, *)
public struct RoomJoinSections: View
{
    @Bindable public var model: RoomLobbyModel
    public var showsHostButton: Bool
    @State private var isEnteringAddress = false
    @State private var address = ""

    public init(model: RoomLobbyModel, showsHostButton: Bool = true)
    {
        self.model = model
        self.showsHostButton = showsHostButton
    }

    public var body: some View {
        let strings = self.model.strings
        if let notice = self.model.notice
        {
            Section {
                Label(notice, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange)
            }
        }

        if let invite = self.model.pendingInvite
        {
            Section {
                Button { self.model.join(invite) } label: {
                    Label(strings.joinInvite(invite.label), systemImage: "person.2.fill")
                }
            }
        }

        Section(strings.yourName) {
            TextField(strings.namePlaceholder, text: self.$model.playerName)
                .textInputAutocapitalization(.words)
                .autocorrectionDisabled()
                .submitLabel(.done)
        }

        if self.showsHostButton
        {
            Section {
                Button { self.model.hostRoom() } label: {
                    Label(strings.hostRoom, systemImage: "antenna.radiowaves.left.and.right")
                }
            }
        }

        Section {
            if self.model.rooms.isEmpty
            {
                HStack(spacing: 12) {
                    ProgressView()
                    Text(strings.searching).foregroundStyle(.secondary)
                }
            }
            ForEach(self.model.rooms, id: \.name) { room in
                Button { self.model.join(room) } label: {
                    HStack {
                        Label(room.name, systemImage: "person.3")
                        Spacer()
                        if let detail = self.model.controller.roomDetail(room)
                        {
                            Text(detail).font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
                .disabled(!self.model.canJoin(room))
            }
        } header: {
            Text(strings.nearbyRooms)
        } footer: {
            Text(strings.sameNetworkHint)
        }

        Section {
            if UIImagePickerController.isSourceTypeAvailable(.camera)
            {
                Button { self.model.isScanning = true } label: { Label(strings.scanInvite, systemImage: "qrcode.viewfinder") }
            }
            Button { self.model.joinFromPasteboard() } label: { Label(strings.pasteInvite, systemImage: "doc.on.clipboard") }
            Button { self.isEnteringAddress = true } label: { Label(strings.enterAddress, systemImage: "keyboard") }
            if let error = self.model.joinError
            {
                Text(error).font(.footnote).foregroundStyle(.orange)
            }
        }
        .alert(strings.enterAddress, isPresented: self.$isEnteringAddress) {
            TextField(strings.addressPlaceholder, text: self.$address)
                .keyboardType(.numbersAndPunctuation)
                .autocorrectionDisabled()
            Button(strings.cancel, role: .cancel) {}
            Button(strings.join) { self.model.join(text: self.address) }
        }
    }
}

// MARK: - Hosting

/// The host's room: the QR code beside (or above) the players, Share, Start and Close.
@available(iOS 17.0, *)
public struct RoomHostSections: View
{
    public var model: RoomLobbyModel
    /// Shows the Start button (off when the app starts the game on its own).
    public var showsStartButton: Bool
    public var qrStyle: RoomQRCodeStyle?

    public init(model: RoomLobbyModel, showsStartButton: Bool = true, qrStyle: RoomQRCodeStyle? = nil)
    {
        self.model = model
        self.showsStartButton = showsStartButton
        self.qrStyle = qrStyle
    }

    public var body: some View {
        let strings = self.model.strings
        Section(strings.yourRoom) {
            ViewThatFits(in: .horizontal) {
                HStack(alignment: .top, spacing: 24) {
                    self.code.frame(width: 300)
                    self.playerList.frame(minWidth: 260, maxWidth: .infinity)
                }
                .frame(minWidth: RoomLayout.sideBySideWidth - 80)

                VStack(spacing: 16) {
                    self.code
                    self.playerList
                }
            }
            .padding(.vertical, 8)

            if let invite = self.model.invite
            {
                ShareLink(item: invite.url) { Label(strings.shareInvite, systemImage: "square.and.arrow.up") }
            }
            if self.showsStartButton && self.model.roster?.phase == .lobby
            {
                Button { self.model.startGame() } label: {
                    Label(self.model.canStart ? strings.start : strings.waitingForPlayers, systemImage: "play.fill")
                        .font(.headline)
                }
                .disabled(!self.model.canStart)
            }
            Button(strings.closeRoom, role: .destructive) { self.model.leave() }
        }
    }

    @ViewBuilder
    private var code: some View {
        let strings = self.model.strings
        VStack(spacing: 10) {
            if let invite = self.model.invite
            {
                RoomQRCodeView(invite: invite, style: self.qrStyle)
                Text(strings.scanHint)
                    .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
                Text(verbatim: "\(invite.host):\(invite.port)")
                    .font(.caption.monospaced()).foregroundStyle(.secondary)
                    .textSelection(.enabled)
            }
            else if self.model.state == .opening
            {
                ProgressView()
                Text(strings.opening).font(.footnote).foregroundStyle(.secondary)
            }
            else
            {
                Label(strings.noNetwork, systemImage: "wifi.exclamationmark")
                    .font(.footnote).foregroundStyle(.orange)
            }
        }
        .frame(maxWidth: .infinity)
    }

    private var playerList: some View {
        let strings = self.model.strings
        return VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(strings.players).font(.headline)
                Spacer()
                Text(strings.playerCount(self.model.players.count, self.model.maxPlayers))
                    .font(.subheadline).foregroundStyle(.secondary).monospacedDigit()
            }
            ForEach(self.model.players, id: \.seat) { player in
                HStack {
                    RoomPlayerLabel(player: player, strings: strings, isSelf: player.isHost)
                    Spacer()
                    if !player.isHost
                    {
                        Button(role: .destructive) { self.model.kick(seat: player.seat) } label: {
                            Image(systemName: "xmark.circle.fill")
                        }
                        .buttonStyle(.borderless)
                        .accessibilityLabel(Text("\(strings.remove) \(player.name)"))
                    }
                }
                .padding(.vertical, 2)
            }
        }
    }
}

/// A player's name with Host / You / Away badges.
@available(iOS 17.0, *)
public struct RoomPlayerLabel: View
{
    public var player: RoomPlayer
    public var strings: RoomStrings
    public var isSelf: Bool

    public init(player: RoomPlayer, strings: RoomStrings, isSelf: Bool)
    {
        self.player = player
        self.strings = strings
        self.isSelf = isSelf
    }

    private var badges: [String] {
        var badges: [String] = []
        if self.player.isHost { badges.append(self.strings.hostBadge) }
        if self.isSelf { badges.append(self.strings.youBadge) }
        if !self.player.isConnected { badges.append(self.strings.awayBadge) }
        return badges
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(self.player.name)
                .foregroundStyle(self.player.isConnected ? .primary : .secondary)
            if !self.badges.isEmpty
            {
                Text(self.badges.joined(separator: " · ")).font(.caption).foregroundStyle(.secondary)
            }
        }
        .accessibilityElement(children: .combine)
    }
}

// MARK: - Waiting

/// A guest reaching the room, winning its seat back, or waiting for the host to start.
@available(iOS 17.0, *)
public struct RoomWaitingSections: View
{
    public var model: RoomLobbyModel

    public init(model: RoomLobbyModel)
    {
        self.model = model
    }

    public var body: some View {
        let strings = self.model.strings
        switch self.model.state
        {
        case .opening:
            self.progress(strings.opening, button: strings.cancel)
        case .connecting(let label):
            self.progress(strings.joining(label), button: strings.cancel)
        case .reconnecting(let label):
            self.progress(strings.reconnecting(label), button: strings.leave)
        case .joined:
            Section {
                if self.model.roster?.phase == .lobby
                {
                    HStack(spacing: 12) {
                        ProgressView()
                        Text(strings.waitingForHost)
                    }
                }
                ForEach(self.model.players, id: \.seat) { player in
                    RoomPlayerLabel(player: player, strings: strings, isSelf: player.seat == self.model.seat)
                }
            } header: {
                HStack {
                    Text(self.model.roster?.name ?? strings.players)
                    Spacer()
                    Text(strings.playerCount(self.model.players.count, self.model.maxPlayers)).monospacedDigit()
                }
            }
            Section {
                Button(strings.leave, role: .destructive) { self.model.leave() }
            }
        case .idle, .hosting:
            EmptyView()
        }
    }

    private func progress(_ message: String, button: String) -> some View {
        Section {
            HStack(spacing: 12) {
                ProgressView()
                Text(message)
            }
            Button(button, role: .destructive) { self.model.leave() }
        }
    }
}

// MARK: - Whole lobby

/// The sections for the lobby's current state.
@available(iOS 17.0, *)
public struct RoomLobbySections: View
{
    public var model: RoomLobbyModel
    public var showsHostButton: Bool
    public var showsStartButton: Bool
    public var qrStyle: RoomQRCodeStyle?

    public init(model: RoomLobbyModel, showsHostButton: Bool = true, showsStartButton: Bool = true,
                qrStyle: RoomQRCodeStyle? = nil)
    {
        self.model = model
        self.showsHostButton = showsHostButton
        self.showsStartButton = showsStartButton
        self.qrStyle = qrStyle
    }

    public var body: some View {
        switch self.model.state
        {
        case .idle:
            RoomJoinSections(model: self.model, showsHostButton: self.showsHostButton)
        case .opening, .hosting:
            RoomHostSections(model: self.model, showsStartButton: self.showsStartButton, qrStyle: self.qrStyle)
        case .connecting, .reconnecting, .joined:
            RoomWaitingSections(model: self.model)
        }
    }
}

/// A complete lobby screen: the app's header, the lobby sections and the QR scanner.
@available(iOS 17.0, *)
public struct RoomLobbyView<Header: View>: View
{
    public var model: RoomLobbyModel
    public var title: String
    public var showsHostButton: Bool
    public var onDone: (() -> Void)?
    public var header: Header

    public init(model: RoomLobbyModel, title: String, showsHostButton: Bool = true, onDone: (() -> Void)? = nil,
                @ViewBuilder header: () -> Header)
    {
        self.model = model
        self.title = title
        self.showsHostButton = showsHostButton
        self.onDone = onDone
        self.header = header()
    }

    public var body: some View {
        NavigationStack {
            List {
                self.header
                RoomLobbySections(model: self.model, showsHostButton: self.showsHostButton)
            }
            .navigationTitle(self.title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                if let onDone = self.onDone
                {
                    ToolbarItem(placement: .confirmationAction) { Button(self.model.strings.done, action: onDone) }
                }
            }
            .roomScanner(self.model)
        }
        .onAppear { self.model.startBrowsing() }
        .onDisappear { self.model.stopBrowsing() }
    }
}

@available(iOS 17.0, *)
extension RoomLobbyView where Header == EmptyView
{
    public init(model: RoomLobbyModel, title: String, showsHostButton: Bool = true, onDone: (() -> Void)? = nil)
    {
        self.init(model: model, title: title, showsHostButton: showsHostButton, onDone: onDone) { EmptyView() }
    }
}
#endif
