//
//  RoomLobbyController.swift
//  CommonRoomsUI
//
//  The state behind the room screens, shared by the SwiftUI and UIKit versions: the
//  player's name, the nearby list, hosting or joining, the players, and what to say when
//  a room ends. The app keeps the game: it observes the host or guest this creates (see
//  `onHostCreated` / `onGuestCreated`) for its own messages.
//
//  Main thread only.
//
//  Legacy-safe: Foundation only.
//

import Foundation
#if canImport(CommonRooms)
import CommonRooms
#endif

public final class RoomLobbyController
{
    public enum State: Equatable
    {
        /// Choosing to host or join (see `notice` for why the last room ended).
        case idle
        /// Host: the room is opening.
        case opening
        /// Host: the room is open (see `roster.phase`).
        case hosting
        /// Guest: reaching the room (its label).
        case connecting(String)
        /// Guest: the connection dropped; winning the seat back.
        case reconnecting(String)
        /// Guest: seated (see `roster.phase`).
        case joined
    }

    public let configuration: RoomConfiguration
    public var strings: RoomStrings

    // MARK: Read by the screens

    public private(set) var state = State.idle { didSet { self.changed() } }
    /// The room as everyone sees it, while hosting or joined.
    public private(set) var roster: RoomRoster? { didSet { self.changed() } }
    /// The invite to show while hosting.
    public private(set) var invite: RoomInvite? { didSet { self.changed() } }
    /// Rooms nearby, while browsing.
    public private(set) var rooms: [RoomListing] = [] { didSet { self.changed() } }
    /// This device's seat (0 while hosting).
    public private(set) var seat: Int? { didSet { self.changed() } }
    /// Why the last room ended or could not open, in the app's words.
    public var notice: String? { didSet { self.changed() } }
    /// An invite opened from outside the app (Camera, Messages), offered on the join screen.
    public var pendingInvite: RoomInvite? { didSet { self.changed() } }

    public private(set) var host: RoomHost?
    public private(set) var guest: RoomGuest?

    public var playerName: String {
        didSet
        {
            if let key = self.nameDefaultsKey { UserDefaults.standard.set(self.playerName, forKey: key) }
            self.changed()
        }
    }

    // MARK: Set by the app

    /// The room's title in the nearby list, from the player's name (default: the name).
    public var roomName: (String) -> String = { $0 }
    public var roomAttributes: [String: String] = [:]
    /// Shown before joining: in the nearby list and the invite (see RoomHost).
    public var advertisedAttributes: [String: String] = [:]
    public var playerAttributes: [String: String] = [:]
    /// The host's admission check (see RoomHost.admission).
    public var admission: ((RoomJoinRequest) -> RoomRejection?)?
    /// Players needed, the host included, before Start is enabled.
    public var minimumPlayers = 2
    /// Which nearby rooms can be joined (others are listed, but disabled).
    public var canJoin: (RoomListing) -> Bool = { _ in true }
    /// A short note shown beside a nearby room ("DS", "3 of 8"), from its advertised values.
    public var roomDetail: (RoomListing) -> String? = { _ in nil }
    /// Where the host's and guest's own events go for the app; nil is the room's queue.
    public var eventQueue: DispatchQueue? = .main
    public var transport: RoomTransport = RoomNetworkTransport()
    public var inviteWebPage: URL?
    /// The host's address for invites (see RoomHost).
    public var addressProvider: () -> String? = RoomLocalAddress.current
    /// Called with each new host before it opens, to observe it and set it up.
    public var onHostCreated: ((RoomHost) -> Void)?
    /// Called with each new guest before it connects.
    public var onGuestCreated: ((RoomGuest) -> Void)?
    /// Called when the host taps Start (after the phase moved to playing).
    public var onStart: (() -> Void)?

    private let nameDefaultsKey: String?
    private let observers = RoomObserverList()
    private var roomObservation: RoomObservation?
    private var browser: RoomBrowser?
    private var browserObservation: RoomObservation?

    /// - Parameters:
    ///   - nameDefaultsKey: where the player's name is kept between launches (nil: not kept).
    ///   - defaultName: the name before the player chooses one.
    public init(configuration: RoomConfiguration, strings: RoomStrings = .english,
                nameDefaultsKey: String? = "CommonRooms.playerName", defaultName: String = "")
    {
        self.configuration = configuration
        self.strings = strings
        self.nameDefaultsKey = nameDefaultsKey
        self.playerName = nameDefaultsKey.flatMap { UserDefaults.standard.string(forKey: $0) } ?? defaultName
    }

    /// Calls `handler` on the main thread after anything changes.
    public func observe(_ handler: @escaping () -> Void) -> RoomObservation
    {
        return self.observers.add(handler)
    }

    public var isHost: Bool { return self.host != nil }

    /// The roster's players, or just this player while choosing.
    public var players: [RoomPlayer] { return self.roster?.players ?? [] }

    /// Whether the host can start: enough connected players, still in the lobby.
    public var canStart: Bool {
        return self.isHost && RoomLobbyController.canStart(self.roster, minimumPlayers: self.minimumPlayers)
    }

    /// The Start rule both UI kits use: still in the lobby, with enough connected players.
    public static func canStart(_ roster: RoomRoster?, minimumPlayers: Int) -> Bool
    {
        guard let roster = roster, roster.phase == .lobby else { return false }
        return roster.players.filter { $0.isConnected }.count >= minimumPlayers
    }

    private var trimmedName: String {
        let name = self.playerName.trimmingCharacters(in: .whitespacesAndNewlines)
        return name.isEmpty ? self.strings.namePlaceholder : name
    }

    // MARK: Browsing

    /// Lists nearby rooms until `stopBrowsing()`.
    public func startBrowsing()
    {
        if self.browser == nil
        {
            let browser = RoomBrowser(configuration: self.configuration)
            self.browserObservation = browser.observe { [weak self] rooms in self?.rooms = rooms }
            self.browser = browser
        }
        self.browser?.excludedNames = self.host.map { [$0.serviceName] } ?? []
        self.browser?.start()
    }

    public func stopBrowsing()
    {
        self.browser?.stop()
        self.browser = nil
        self.browserObservation = nil
        self.rooms = []
    }

    // MARK: Hosting

    /// Opens a room.
    public func hostRoom(transport: RoomTransport? = nil)
    {
        self.endRoom()
        self.notice = nil
        let name = self.trimmedName
        let host = RoomHost(configuration: self.configuration, playerName: name, roomName: self.roomName(name),
                            playerAttributes: self.playerAttributes, roomAttributes: self.roomAttributes,
                            advertisedAttributes: self.advertisedAttributes, transport: transport ?? self.transport,
                            callbackQueue: self.eventQueue, addressProvider: self.addressProvider)
        host.admission = self.admission
        self.roomObservation = host.observe { [weak self, weak host] event in
            RoomLobbyController.onMain { [weak self] in
                guard let self = self, let host = host, host === self.host else { return }
                self.hostEvent(event, host: host)
            }
        }
        self.host = host
        self.seat = 0
        self.roster = host.roster
        self.state = .opening
        self.browser?.excludedNames = [host.serviceName]
        self.onHostCreated?(host)
        host.open()
    }

    /// Host: moves the room to playing and tells the app.
    public func startGame()
    {
        guard let host = self.host, self.canStart else { return }
        host.setPhase(.playing)
        self.onStart?()
    }

    public func kick(seat: Int)
    {
        self.host?.kick(seat: seat)
    }

    // MARK: Joining

    public func join(_ listing: RoomListing)
    {
        self.startGuest(label: listing.name) { $0.join(listing) }
    }

    public func join(_ invite: RoomInvite)
    {
        self.pendingInvite = nil
        self.startGuest(label: invite.label) { $0.join(invite) }
    }

    /// Joins the invite or address in `text`. False (with nothing started) if there is none.
    @discardableResult
    public func join(text: String) -> Bool
    {
        guard let invite = RoomInvite(text: text, scheme: self.configuration.urlScheme, webPage: self.inviteWebPage) else { return false }
        self.join(invite)
        return true
    }

    /// Whether `text` is an invite of this app (for the QR scanner).
    public func isInvite(_ text: String) -> Bool
    {
        return RoomInvite(text: text, scheme: self.configuration.urlScheme, webPage: self.inviteWebPage) != nil
    }

    /// Leaves the room, or closes it when hosting.
    public func leave()
    {
        self.endRoom()
        self.notice = nil
        self.state = .idle
    }

    /// The app is back on screen.
    public func resume()
    {
        self.host?.resume()
        self.guest?.resume()
        if self.browser != nil { self.browser?.start() }
    }

    // MARK: Private

    private func startGuest(label: String, connect: (RoomGuest) -> Void)
    {
        self.endRoom()
        self.notice = nil
        let guest = RoomGuest(configuration: self.configuration, playerName: self.trimmedName,
                              playerAttributes: self.playerAttributes, transport: self.transport,
                              callbackQueue: self.eventQueue)
        self.roomObservation = guest.observe { [weak self, weak guest] event in
            RoomLobbyController.onMain { [weak self] in
                guard let self = self, let guest = guest, guest === self.guest else { return }
                self.guestEvent(event, label: label)
            }
        }
        self.guest = guest
        self.state = .connecting(label)
        self.onGuestCreated?(guest)
        connect(guest)
    }

    private func endRoom()
    {
        self.roomObservation = nil
        self.host?.close()
        self.host = nil
        self.guest?.leave()
        self.guest = nil
        self.roster = nil
        self.invite = nil
        self.seat = nil
        self.browser?.excludedNames = []
    }

    private func hostEvent(_ event: RoomHostEvent, host: RoomHost)
    {
        switch event
        {
        case .opened(let invite), .inviteChanged(let invite):
            self.invite = invite
            self.state = .hosting
        case .rosterChanged(let roster):
            self.roster = roster
        case .closed(let error):
            if error != nil
            {
                self.endRoom()
                self.notice = self.strings.hostFailed
                self.state = .idle
            }
        case .playerJoined, .playerReconnected, .playerInterrupted, .playerLeft, .message, .suspended:
            break
        }
    }

    private func guestEvent(_ event: RoomGuestEvent, label: String)
    {
        switch event
        {
        case .connecting(let label):
            self.state = .connecting(label)
        case .joined(let seat, let roster):
            self.seat = seat
            self.roster = roster
            self.state = .joined
        case .reconnected(let roster):
            self.roster = roster
            self.state = .joined
        case .rosterChanged(let roster):
            self.roster = roster
        case .interrupted:
            self.state = .reconnecting(self.roster?.name ?? label)
        case .ended(let reason):
            self.roomObservation = nil
            self.guest = nil
            self.roster = nil
            self.seat = nil
            self.notice = self.strings.message(for: reason)
            self.state = .idle
        case .message:
            break
        }
    }

    private func changed()
    {
        self.observers.notify()
    }

    static func onMain(_ work: @escaping () -> Void)
    {
        if Thread.isMainThread { work() } else { DispatchQueue.main.async(execute: work) }
    }
}

/// Change callbacks for the lobby controller.
final class RoomObserverList
{
    private var handlers: [Int: () -> Void] = [:]
    private var nextID = 0

    func add(_ handler: @escaping () -> Void) -> RoomObservation
    {
        self.nextID += 1
        let id = self.nextID
        self.handlers[id] = handler
        return RoomObservation { [weak self] in self?.handlers[id] = nil }
    }

    func notify()
    {
        for key in self.handlers.keys.sorted() { self.handlers[key]?() }
    }
}
