//
//  RoomHost.swift
//  CommonRooms
//
//  Opens a room on the local network: listens, advertises it with Bonjour, seats up to
//  maxPlayers - 1 guests, keeps a dropped guest's seat for the rejoin window, and carries
//  the app's messages to one guest or all of them. The host is the authority: guests send
//  their moves to it and it decides what everyone sees.
//
//  All work happens on the room's own serial queue; events reach observers on the callback
//  queue (main by default, or the room's queue itself when it is nil, for low latency).
//
//  Legacy-safe: Foundation and Dispatch only.
//

import Foundation

/// What a host's observers hear.
public enum RoomHostEvent
{
    /// The room is listening. The invite is nil when the device has no local network address
    /// (nearby discovery may still work peer to peer).
    case opened(RoomInvite?)
    /// The address in the invite changed (Wi-Fi or the hotspot came or went).
    case inviteChanged(RoomInvite?)
    /// A new guest took a seat.
    case playerJoined(RoomPlayer)
    /// A dropped guest came back to its seat.
    case playerReconnected(RoomPlayer)
    /// A guest's connection dropped; its seat is held for the rejoin window.
    case playerInterrupted(RoomPlayer)
    /// A guest is gone: `.left` (said goodbye), `.kicked`, or `.lost` (did not come back).
    case playerLeft(RoomPlayer, RoomEndReason)
    /// Anything about the room changed (players, phase, attributes).
    case rosterChanged(RoomRoster)
    /// An app message from a guest; its `seat` says which one.
    case message(RoomMessage)
    /// iOS closed the listener while the app was away. Call `resume()` when it is back.
    case suspended
    /// The room is closed: by `close()` (nil) or because it could not open (the error).
    case closed(Error?)
}

/// What the host's admission check sees about a guest.
public struct RoomJoinRequest
{
    public var name: String
    public var attributes: [String: String]
    public var capabilities: [String]
    public var appProtocol: Int
    /// The guest proved it has the invite's key.
    public var hasInviteKey: Bool
    /// The guest is coming back to a seat it had.
    public var isReturning: Bool

    public init(name: String, attributes: [String: String] = [:], capabilities: [String] = [], appProtocol: Int = 1,
                hasInviteKey: Bool = false, isReturning: Bool = false)
    {
        self.name = name
        self.attributes = attributes
        self.capabilities = capabilities
        self.appProtocol = appProtocol
        self.hasInviteKey = hasInviteKey
        self.isReturning = isReturning
    }
}

public final class RoomHost
{
    public let configuration: RoomConfiguration
    /// The key in this room's invites.
    public let key: String
    /// Decides whether a guest may join, on the room's queue: return a rejection to refuse.
    /// Set it before `open()`.
    public var admission: ((RoomJoinRequest) -> RoomRejection?)?

    private let transport: RoomTransport
    private let queue = DispatchQueue(label: "commonUtils.rooms.host", qos: .userInteractive)
    private let callbackQueue: DispatchQueue?
    private let addressProvider: () -> String?
    private let observers = RoomObservers<RoomHostEvent>()

    fileprivate enum State { case idle, opening, open, suspended, closed }

    fileprivate final class Connection
    {
        let link: RoomLink
        let nonce: String
        var seat: Int?
        var timeout: DispatchWorkItem?

        init(link: RoomLink, nonce: String)
        {
            self.link = link
            self.nonce = nonce
        }
    }

    // Room queue only.
    private var state = State.idle
    private var listener: RoomListener?
    private var port: UInt16?
    private var seating: RoomSeating
    private var phase = RoomPhase.lobby
    private var roomName: String
    private var roomAttributes: [String: String]
    private var advertisedAttributes: [String: String]
    private var connections: [ObjectIdentifier: Connection] = [:]
    private var seatLinks: [Int: ObjectIdentifier] = [:]
    private var currentInvite: RoomInvite?

    // Snapshots for any thread.
    private let snapshotLock = NSLock()
    private var rosterSnapshot: RoomRoster
    private var inviteSnapshot: RoomInvite?
    private var isOpenSnapshot = false

    /// - Parameters:
    ///   - playerName: the host player's name (seat 0).
    ///   - roomName: the room's title in the nearby list; the player's name by default.
    ///   - playerAttributes: the host player's own values.
    ///   - roomAttributes: the room's values, sent to every guest in the roster.
    ///   - advertisedAttributes: values shown before joining: in the Bonjour TXT record and in
    ///     the invite link (keep them short; "v", "a", "m", "n", "k" are taken).
    ///   - callbackQueue: where observers are called; nil calls them on the room's queue.
    public init(configuration: RoomConfiguration, playerName: String, roomName: String? = nil,
                playerAttributes: [String: String] = [:], roomAttributes: [String: String] = [:],
                advertisedAttributes: [String: String] = [:], transport: RoomTransport = RoomNetworkTransport(),
                callbackQueue: DispatchQueue? = .main, addressProvider: @escaping () -> String? = RoomLocalAddress.current)
    {
        self.configuration = configuration
        self.key = RoomProof.randomHex(byteCount: 8)
        self.transport = transport
        self.callbackQueue = callbackQueue
        self.addressProvider = addressProvider
        self.roomName = RoomServiceName.make(roomName ?? playerName)
        self.roomAttributes = roomAttributes
        self.advertisedAttributes = advertisedAttributes
        let host = RoomPlayer(seat: 0, name: playerName, attributes: playerAttributes,
                              capabilities: configuration.capabilities.sorted(), appProtocol: configuration.appProtocol)
        self.seating = RoomSeating(host: host, maxPlayers: configuration.maxPlayers)
        self.rosterSnapshot = RoomRoster(name: self.roomName, phase: .lobby, maxPlayers: configuration.maxPlayers,
                                         attributes: roomAttributes, players: [host])
    }

    // MARK: Observing and state

    /// Calls `handler` with every event until the observation is cancelled or released.
    public func observe(_ handler: @escaping (RoomHostEvent) -> Void) -> RoomObservation
    {
        return self.observers.add(handler)
    }

    /// The room as guests see it.
    public var roster: RoomRoster {
        self.snapshotLock.lock()
        defer { self.snapshotLock.unlock() }
        return self.rosterSnapshot
    }

    /// The current invite. An active internet invitation takes precedence over the local one.
    public var invite: RoomInvite? {
        self.snapshotLock.lock()
        defer { self.snapshotLock.unlock() }
        return self.inviteSnapshot
    }

    public var isOpen: Bool {
        self.snapshotLock.lock()
        defer { self.snapshotLock.unlock() }
        return self.isOpenSnapshot
    }

    /// The Bonjour name the room advertises (a nearby list leaves it out).
    public var serviceName: String { return self.roster.name }

    // MARK: Room lifecycle

    /// Starts listening and advertising.
    public func open()
    {
        self.queue.async {
            guard self.state == .idle else { return }
            self.state = .opening
            self.openListener(port: nil)
        }
    }

    /// Says goodbye to every guest and closes the room.
    public func close()
    {
        self.queue.async {
            guard self.state != .closed else { return }
            self.state = .closed
            let bye = RoomEnvelope.control(RoomControlTag.bye, RoomBye(reason: .closed))
            for connection in self.connections.values
            {
                if connection.seat != nil, let bye = bye { connection.link.send(bye) }
                self.detach(connection)
            }
            self.connections.removeAll()
            self.seatLinks.removeAll()
            self.listener?.stop()
            self.listener = nil
            self.updateSnapshot(open: false)
            self.emit(.closed(nil))
        }
    }

    /// The app is back on screen: reopen a listener iOS closed (same port, key and name, so
    /// invites and returning guests still work) and refresh the invite's address.
    public func resume()
    {
        self.queue.async {
            self.expireHeldSeats()
            switch self.state
            {
            case .suspended:
                if let port = self.port { self.openListener(port: port) }
            case .open:
                self.refreshInvite()
            default:
                break
            }
        }
    }

    // MARK: Players and messages

    /// Removes a guest; it is told it was removed and does not come back on its own.
    public func kick(seat: Int)
    {
        self.queue.async {
            guard seat != 0 else { return }
            if let id = self.seatLinks[seat], let connection = self.connections[id]
            {
                if let bye = RoomEnvelope.control(RoomControlTag.bye, RoomBye(reason: .kicked)) { connection.link.send(bye) }
                self.drop(connection)
            }
            if let player = self.seating.remove(seat: seat)
            {
                self.emit(.playerLeft(player, .kicked))
                self.publishRoster()
            }
        }
    }

    /// Sends an app message to one guest. Its `seat` says who it is from (0, the host, by
    /// default; a guest's seat when relaying that guest's move).
    public func send(_ message: RoomMessage, to seat: Int)
    {
        self.send(message, to: [seat])
    }

    public func send(_ message: RoomMessage, to seats: [Int])
    {
        let payload = RoomEnvelope(kind: .app, seat: message.seat, tag: message.tag, body: message.body).encoded()
        self.queue.async {
            guard self.fits(payload, tag: message.tag) else { return }
            for seat in seats
            {
                if let id = self.seatLinks[seat], let connection = self.connections[id] { connection.link.send(payload) }
            }
        }
    }

    /// Sends an app message to every connected guest, except `excluded` seats.
    public func broadcast(_ message: RoomMessage, excluding excluded: Set<Int> = [])
    {
        let payload = RoomEnvelope(kind: .app, seat: message.seat, tag: message.tag, body: message.body).encoded()
        self.queue.async {
            guard self.fits(payload, tag: message.tag) else { return }
            for (seat, id) in self.seatLinks where !excluded.contains(seat)
            {
                self.connections[id]?.link.send(payload)
            }
        }
    }

    /// Moves the game to a new phase. While not in the lobby, only returning players may join
    /// (unless the configuration allows late joins).
    public func setPhase(_ phase: RoomPhase)
    {
        self.queue.async {
            guard self.phase != phase else { return }
            self.phase = phase
            self.publishRoster()
        }
    }

    /// Replaces the room's values in the roster.
    public func setRoomAttributes(_ attributes: [String: String])
    {
        self.queue.async {
            self.roomAttributes = attributes
            self.publishRoster()
        }
    }
}

// MARK: - Room queue

private extension RoomHost
{
    func emit(_ event: RoomHostEvent)
    {
        self.observers.notify(event, on: self.callbackQueue)
    }

    var txtRecord: [String: String] {
        var txt = self.advertisedAttributes
        txt["v"] = String(RoomProtocol.version)
        txt["a"] = self.configuration.appID
        txt["m"] = String(self.configuration.maxPlayers)
        return txt
    }

    func openListener(port: UInt16?)
    {
        do
        {
            let listener = try self.transport.makeListener(configuration: self.configuration, port: port,
                                                           serviceName: self.roomName, txt: self.txtRecord)
            listener.onEvent = { [weak self, weak listener] event in
                guard let self = self, let listener = listener, listener === self.listener else { return }
                self.listenerEvent(event)
            }
            self.listener = listener
            listener.start(queue: self.queue)
        }
        catch
        {
            if port == nil
            {
                self.fail(error)
            }
            else
            {
                // Still suspended; the next resume() tries again.
                self.state = .suspended
            }
        }
    }

    func listenerEvent(_ event: RoomListenerEvent)
    {
        switch event
        {
        case .ready(let port):
            let firstTime = self.port == nil
            self.port = port
            self.state = .open
            if firstTime
            {
                self.currentInvite = self.makeInvite()
                self.updateSnapshot(open: true)
                self.emit(.opened(self.currentInvite))
            }
            else
            {
                self.updateSnapshot(open: true)
                self.refreshInvite()
            }

        case .link(let link):
            guard self.state == .open || self.state == .opening else {
                link.close()
                return
            }
            self.accept(link)

        case .failed(let error):
            self.listener?.stop()
            self.listener = nil
            if self.port != nil
            {
                self.state = .suspended
                self.emit(.suspended)
            }
            else
            {
                self.fail(error)
            }
        }
    }

    func fail(_ error: Error)
    {
        self.state = .closed
        for connection in self.connections.values { self.detach(connection) }
        self.connections.removeAll()
        self.seatLinks.removeAll()
        self.listener?.stop()
        self.listener = nil
        self.updateSnapshot(open: false)
        self.emit(.closed(error))
    }

    func makeInvite() -> RoomInvite?
    {
        if let ticket = self.listener?.relayTicket {
            return RoomInvite(scheme: self.configuration.urlScheme, ticket: ticket, name: self.seating.players[0].name)
        }
        guard let port = self.port, port != 0, let address = self.addressProvider() else { return nil }
        return RoomInvite(scheme: self.configuration.urlScheme, host: address, port: port,
                          name: self.seating.players[0].name, key: self.key, fields: self.advertisedAttributes)
    }

    func refreshInvite()
    {
        let invite = self.makeInvite()
        guard invite != self.currentInvite else { return }
        self.currentInvite = invite
        self.updateSnapshot(open: self.state == .open)
        self.emit(.inviteChanged(invite))
    }

    func updateSnapshot(open: Bool)
    {
        let roster = self.makeRoster()
        self.snapshotLock.lock()
        self.rosterSnapshot = roster
        self.inviteSnapshot = self.currentInvite
        self.isOpenSnapshot = open
        self.snapshotLock.unlock()
    }

    func makeRoster() -> RoomRoster
    {
        return RoomRoster(name: self.roomName, phase: self.phase, maxPlayers: self.configuration.maxPlayers,
                          attributes: self.roomAttributes, players: self.seating.players)
    }

    func publishRoster()
    {
        let roster = self.makeRoster()
        if let payload = RoomEnvelope.control(RoomControlTag.roster, roster)
        {
            for id in self.seatLinks.values { self.connections[id]?.link.send(payload) }
        }
        self.updateSnapshot(open: self.state == .open)
        self.emit(.rosterChanged(roster))
    }

    func fits(_ payload: Data, tag: String) -> Bool
    {
        guard payload.count <= self.configuration.maximumMessageSize else {
            NSLog("CommonRooms: dropping \"%@\" (%d bytes), above the room's %d byte limit.", tag, payload.count, self.configuration.maximumMessageSize)
            return false
        }
        return true
    }

    // MARK: Connections

    func accept(_ link: RoomLink)
    {
        let connection = Connection(link: link, nonce: RoomProof.randomHex(byteCount: 16))
        let id = ObjectIdentifier(link)
        self.connections[id] = connection
        link.onEvent = { [weak self] event in self?.linkEvent(id, event) }
        link.start(queue: self.queue)

        let challenge = RoomChallenge(protocol: RoomProtocol.version, minProtocol: RoomProtocol.minimumVersion,
                                      app: self.configuration.appID, appProtocol: self.configuration.appProtocol,
                                      nonce: connection.nonce, access: self.configuration.access,
                                      capabilities: self.configuration.capabilities.sorted())
        if let payload = RoomEnvelope.control(RoomControlTag.challenge, challenge) { link.send(payload) }

        // A connection that never says hello does not hold the room's attention for long.
        let timeout = DispatchWorkItem { [weak self] in
            guard let self = self, let current = self.connections[id], current.seat == nil else { return }
            self.drop(current)
        }
        connection.timeout = timeout
        self.queue.asyncAfter(deadline: .now() + self.configuration.connectTimeout, execute: timeout)
    }

    func linkEvent(_ id: ObjectIdentifier, _ event: RoomLinkEvent)
    {
        guard let connection = self.connections[id] else { return }
        switch event
        {
        case .ready, .waiting:
            break

        case .received(let payload):
            guard let envelope = RoomEnvelope(decoding: payload) else { return }
            switch envelope.kind
            {
            case .control:
                self.handleControl(envelope, from: connection)
            case .app:
                guard let seat = connection.seat else { return }
                self.emit(.message(RoomMessage(tag: envelope.tag, body: envelope.body, seat: seat)))
            }

        case .closed:
            self.connectionClosed(connection)
        }
    }

    func handleControl(_ envelope: RoomEnvelope, from connection: Connection)
    {
        switch envelope.tag
        {
        case RoomControlTag.hello:
            guard connection.seat == nil, let hello = try? RoomJSON.decode(RoomHello.self, from: envelope.body) else { return }
            self.seat(connection, hello: hello)

        case RoomControlTag.bye:
            guard let seat = connection.seat else {
                self.drop(connection)
                return
            }
            self.drop(connection)
            if let player = self.seating.remove(seat: seat)
            {
                self.emit(.playerLeft(player, .left))
                self.publishRoster()
            }

        default:
            break
        }
    }

    func seat(_ connection: Connection, hello: RoomHello)
    {
        guard hello.protocol >= RoomProtocol.minimumVersion, hello.minProtocol <= RoomProtocol.version else {
            self.reject(connection, RoomRejection(.protocolMismatch))
            return
        }
        guard hello.app == self.configuration.appID else {
            self.reject(connection, RoomRejection(.otherGame))
            return
        }

        let proof = hello.proof ?? ""
        let localProof = !proof.isEmpty && RoomProof.verify(proof, key: self.key, appID: self.configuration.appID, nonce: connection.nonce)
        if !proof.isEmpty && !localProof
        {
            self.reject(connection, RoomRejection(.staleInvite))
            return
        }

        let hasKey = localProof || connection.link.hasAuthenticatedInvite
        let resume = hello.resume ?? ""
        let isReturning = self.seating.seat(resumeToken: resume) != nil
        if self.configuration.access == .inviteOnly && !hasKey && !isReturning
        {
            self.reject(connection, RoomRejection(.inviteRequired))
            return
        }

        let shared = Set(hello.capabilities).intersection(self.configuration.capabilities).sorted()
        let request = RoomJoinRequest(name: hello.name, attributes: hello.attributes, capabilities: shared,
                                      appProtocol: hello.appProtocol, hasInviteKey: hasKey, isReturning: isReturning)
        if let rejection = self.admission?(request)
        {
            self.reject(connection, rejection)
            return
        }

        let allowsNew = self.phase == .lobby || self.configuration.allowsLateJoin
        switch self.seating.admit(name: hello.name, attributes: hello.attributes, capabilities: shared,
                                  appProtocol: hello.appProtocol, resume: resume, allowsNewPlayers: allowsNew)
        {
        case .failure(let rejection):
            self.reject(connection, rejection)

        case .success(let admission):
            let seat = admission.player.seat
            if let oldID = self.seatLinks[seat], oldID != ObjectIdentifier(connection.link), let old = self.connections[oldID]
            {
                // The guest came back before its old connection was seen to die.
                self.drop(old)
            }
            connection.seat = seat
            connection.timeout?.cancel()
            connection.timeout = nil
            self.seatLinks[seat] = ObjectIdentifier(connection.link)

            let welcome = RoomWelcome(protocol: RoomProtocol.version, seat: seat, resume: admission.token,
                                      address: connection.link.hasAuthenticatedInvite ? nil : self.addressProvider(),
                                      capabilities: shared, roster: self.makeRoster())
            if let payload = RoomEnvelope.control(RoomControlTag.welcome, welcome) { connection.link.send(payload) }

            if case .resumed = admission
            {
                self.emit(.playerReconnected(admission.player))
            }
            else
            {
                self.emit(.playerJoined(admission.player))
            }
            self.publishRoster()
        }
    }

    func reject(_ connection: Connection, _ rejection: RoomRejection)
    {
        if let payload = RoomEnvelope.control(RoomControlTag.reject, rejection) { connection.link.send(payload) }
        self.drop(connection)
    }

    /// Stops listening to a connection and closes it.
    func drop(_ connection: Connection)
    {
        let id = ObjectIdentifier(connection.link)
        self.detach(connection)
        self.connections[id] = nil
        if let seat = connection.seat, self.seatLinks[seat] == id { self.seatLinks[seat] = nil }
    }

    func detach(_ connection: Connection)
    {
        connection.timeout?.cancel()
        connection.timeout = nil
        connection.link.onEvent = nil
        connection.link.close()
    }

    func connectionClosed(_ connection: Connection)
    {
        let id = ObjectIdentifier(connection.link)
        connection.timeout?.cancel()
        self.connections[id] = nil
        guard let seat = connection.seat, self.seatLinks[seat] == id else { return }
        self.seatLinks[seat] = nil
        guard self.state != .closed else { return }

        let window = self.configuration.rejoinWindow
        if window > 0, let player = self.seating.interrupt(seat: seat, until: Date().addingTimeInterval(window))
        {
            self.emit(.playerInterrupted(player))
            self.publishRoster()
            self.queue.asyncAfter(deadline: .now() + window + 0.05) { [weak self] in self?.expireHeldSeats() }
        }
        else if let player = self.seating.remove(seat: seat)
        {
            self.emit(.playerLeft(player, .lost))
            self.publishRoster()
        }
    }

    func expireHeldSeats()
    {
        guard self.state != .closed else { return }
        let expired = self.seating.expire(now: Date())
        guard !expired.isEmpty else { return }
        for player in expired { self.emit(.playerLeft(player, .lost)) }
        self.publishRoster()
    }
}
