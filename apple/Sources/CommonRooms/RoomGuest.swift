//
//  RoomGuest.swift
//  CommonRooms
//
//  Joins a room: connects, answers the host's challenge (with the invite key's proof),
//  takes the seat it is given, follows the roster, and exchanges the app's messages.
//  When the connection drops (the phone slept), it keeps trying to get its seat back
//  with its resume token until the rejoin window closes.
//
//  Legacy-safe: Foundation and Dispatch only.
//

import Foundation

/// What a guest's observers hear.
public enum RoomGuestEvent
{
    /// Trying to reach the room (its label: the host's or the room's name, or an address).
    case connecting(String)
    /// Seated.
    case joined(seat: Int, roster: RoomRoster)
    /// The room changed: players, phase or attributes.
    case rosterChanged(RoomRoster)
    /// An app message from the host; its `seat` says who it is from.
    case message(RoomMessage)
    /// The connection dropped; trying to get back to the seat.
    case interrupted
    /// Back in the seat after an interruption.
    case reconnected(RoomRoster)
    /// Out of the room for good. Join again to play again.
    case ended(RoomEndReason)
}

public final class RoomGuest
{
    public enum Status: Equatable
    {
        case idle
        case connecting
        case joined
        case reconnecting
        case ended(RoomEndReason)
    }

    public let configuration: RoomConfiguration

    private let transport: RoomTransport
    private let queue = DispatchQueue(label: "commonUtils.rooms.guest", qos: .userInteractive)
    private let callbackQueue: DispatchQueue?
    private let observers = RoomObservers<RoomGuestEvent>()
    /// Seconds between attempts to get back after a drop.
    private let retryInterval: TimeInterval

    private struct Target
    {
        var endpoint: RoomEndpoint
        var label: String
        var key: String
    }

    // Room queue only.
    private var state = Status.idle
    private var playerName: String
    private var playerAttributes: [String: String]
    private var target: Target?
    private var link: RoomLink?
    private var token: String?
    private var attempt = 0
    private var rejoinDeadline: Date?
    private var relayRetry = RoomRetrySchedule()
    private var usesRelay: Bool {
        if case .relay = self.target?.endpoint { return true }
        return false
    }

    // Snapshots for any thread.
    private let snapshotLock = NSLock()
    private var statusSnapshot = Status.idle
    private var seatSnapshot: Int?
    private var rosterSnapshot: RoomRoster?
    private var addressSnapshot: String?
    private var capabilitiesSnapshot: [String] = []
    private var hostAppProtocolSnapshot: Int?

    /// - Parameter callbackQueue: where observers are called; nil calls them on the room's queue.
    public init(configuration: RoomConfiguration, playerName: String, playerAttributes: [String: String] = [:],
                transport: RoomTransport = RoomNetworkTransport(), callbackQueue: DispatchQueue? = .main,
                retryInterval: TimeInterval = 2)
    {
        self.configuration = configuration
        self.playerName = playerName
        self.playerAttributes = playerAttributes
        self.transport = transport
        self.callbackQueue = callbackQueue
        self.retryInterval = retryInterval
    }

    // MARK: Observing and state

    public func observe(_ handler: @escaping (RoomGuestEvent) -> Void) -> RoomObservation
    {
        return self.observers.add(handler)
    }

    public var status: Status { return self.snapshot { self.statusSnapshot } }
    /// This player's seat once joined.
    public var seat: Int? { return self.snapshot { self.seatSnapshot } }
    public var roster: RoomRoster? { return self.snapshot { self.rosterSnapshot } }
    /// The host's IPv4 address from its welcome.
    public var hostAddress: String? { return self.snapshot { self.addressSnapshot } }
    /// The optional features both this build and the host's support.
    public var capabilities: [String] { return self.snapshot { self.capabilitiesSnapshot } }
    /// The host's app message version, from its challenge.
    public var hostAppProtocol: Int? { return self.snapshot { self.hostAppProtocolSnapshot } }

    private func snapshot<Value>(_ read: () -> Value) -> Value
    {
        self.snapshotLock.lock()
        defer { self.snapshotLock.unlock() }
        return read()
    }

    // MARK: Joining

    /// Joins the room of an invite (proving its key).
    public func join(_ invite: RoomInvite)
    {
        self.join(endpoint: invite.endpoint, label: invite.label, key: invite.key)
    }

    /// Joins a room from the nearby list.
    public func join(_ listing: RoomListing)
    {
        self.join(endpoint: listing.endpoint, label: listing.name, key: "")
    }

    public func join(endpoint: RoomEndpoint, label: String, key: String = "")
    {
        self.queue.async {
            self.tearDown()
            self.target = Target(endpoint: endpoint, label: label, key: key)
            self.token = nil
            self.rejoinDeadline = nil
            self.setStatus(.connecting)
            self.emit(.connecting(label))
            self.connect()
        }
    }

    /// Changes the name and values sent in the next hello (a rejoin included).
    public func setPlayer(name: String, attributes: [String: String])
    {
        self.queue.async {
            self.playerName = name
            self.playerAttributes = attributes
        }
    }

    /// Says goodbye and leaves.
    public func leave()
    {
        self.queue.async {
            guard let link = self.link else {
                if self.state == .reconnecting || self.state == .connecting { self.end(.left) }
                return
            }
            if let bye = RoomEnvelope.control(RoomControlTag.bye, RoomBye(reason: .left)) { link.send(bye) }
            self.end(.left)
        }
    }

    /// Sends an app message to the host.
    public func send(_ message: RoomMessage)
    {
        let seat = self.seat ?? 0
        let payload = RoomEnvelope(kind: .app, seat: seat, tag: message.tag, body: message.body).encoded()
        self.queue.async {
            guard self.state == .joined, let link = self.link else { return }
            guard payload.count <= self.configuration.maximumMessageSize else {
                NSLog("CommonRooms: dropping \"%@\" (%d bytes), above the room's limit.", message.tag, payload.count)
                return
            }
            link.send(payload)
        }
    }

    /// The app is back on screen: if the seat is being won back, try now and give the
    /// window its full length again.
    public func resume()
    {
        self.queue.async {
            guard self.state == .reconnecting else { return }
            if !self.usesRelay {
                self.rejoinDeadline = Date().addingTimeInterval(self.configuration.rejoinWindow)
            }
            if self.link == nil { self.connect() }
        }
    }
}

// MARK: - Room queue

private extension RoomGuest
{
    func emit(_ event: RoomGuestEvent)
    {
        self.observers.notify(event, on: self.callbackQueue)
    }

    func setStatus(_ status: Status)
    {
        self.state = status
        self.snapshotLock.lock()
        self.statusSnapshot = status
        if case .joined = status {} else if case .reconnecting = status {} else { self.seatSnapshot = nil }
        self.snapshotLock.unlock()
    }

    func connect()
    {
        guard let target = self.target else { return }
        if self.state == .reconnecting, let deadline = self.rejoinDeadline, deadline <= Date() {
            self.end(.lost)
            return
        }
        self.attempt += 1
        let attempt = self.attempt
        let link = self.transport.makeLink(to: target.endpoint, configuration: self.configuration)
        self.link = link
        link.onEvent = { [weak self, weak link] event in
            guard let self = self, let link = link, link === self.link else { return }
            self.linkEvent(event)
        }
        link.start(queue: self.queue)

        // Give each attempt a deadline: the first join reports the room unreachable; a rejoin
        // drops the attempt and tries again.
        let attemptLimit = self.state == .reconnecting && !self.usesRelay
            ? min(5, self.configuration.connectTimeout) : self.configuration.connectTimeout
        let limit = min(attemptLimit, self.rejoinDeadline?.timeIntervalSinceNow ?? attemptLimit)
        self.queue.asyncAfter(deadline: .now() + limit) { [weak self] in
            guard let self = self, self.attempt == attempt, self.state != .joined else { return }
            switch self.state
            {
            case .connecting:
                self.end(.unreachable)
            case .reconnecting:
                self.dropLink()
                self.scheduleRetry()
            default:
                break
            }
        }
    }

    func linkEvent(_ event: RoomLinkEvent)
    {
        switch event
        {
        case .ready:
            break

        case .waiting:
            // No route yet. A first join waits for its deadline; a rejoin retries later.
            if self.state == .reconnecting
            {
                self.dropLink()
                self.scheduleRetry()
            }

        case .received(let payload):
            guard let envelope = RoomEnvelope(decoding: payload) else { return }
            switch envelope.kind
            {
            case .control:
                self.handleControl(envelope)
            case .app:
                guard self.state == .joined else { return }
                self.emit(.message(RoomMessage(tag: envelope.tag, body: envelope.body, seat: envelope.seat)))
            }

        case .closed(let error):
            self.link = nil
            self.connectionLost(broken: error is RoomFrameDecoder.Failure)
        }
    }

    func handleControl(_ envelope: RoomEnvelope)
    {
        switch envelope.tag
        {
        case RoomControlTag.challenge:
            guard let challenge = try? RoomJSON.decode(RoomChallenge.self, from: envelope.body) else { return }
            guard challenge.protocol >= RoomProtocol.minimumVersion, challenge.minProtocol <= RoomProtocol.version else {
                self.end(.rejected(RoomRejection(.protocolMismatch)))
                return
            }
            guard challenge.app == self.configuration.appID else {
                self.end(.rejected(RoomRejection(.otherGame)))
                return
            }
            self.snapshotLock.lock()
            self.hostAppProtocolSnapshot = challenge.appProtocol
            self.snapshotLock.unlock()

            let key = self.target?.key ?? ""
            let hello = RoomHello(protocol: RoomProtocol.version, minProtocol: RoomProtocol.minimumVersion,
                                  app: self.configuration.appID, appProtocol: self.configuration.appProtocol,
                                  name: self.playerName,
                                  proof: key.isEmpty ? nil : RoomProof.make(key: key, appID: self.configuration.appID, nonce: challenge.nonce),
                                  resume: self.token, capabilities: self.configuration.capabilities.sorted(),
                                  attributes: self.playerAttributes)
            if let payload = RoomEnvelope.control(RoomControlTag.hello, hello) { self.link?.send(payload) }

        case RoomControlTag.welcome:
            guard let welcome = try? RoomJSON.decode(RoomWelcome.self, from: envelope.body) else { return }
            let returning = self.state == .reconnecting
            self.token = welcome.resume
            self.relayRetry.reset()
            self.rejoinDeadline = nil
            self.setStatus(.joined)
            self.snapshotLock.lock()
            self.seatSnapshot = welcome.seat
            self.rosterSnapshot = welcome.roster
            self.addressSnapshot = welcome.address
            self.capabilitiesSnapshot = welcome.capabilities
            self.snapshotLock.unlock()
            self.emit(returning ? .reconnected(welcome.roster) : .joined(seat: welcome.seat, roster: welcome.roster))

        case RoomControlTag.reject:
            let rejection = (try? RoomJSON.decode(RoomRejection.self, from: envelope.body)) ?? RoomRejection(.custom)
            self.end(.rejected(rejection))

        case RoomControlTag.roster:
            guard self.state == .joined, let roster = try? RoomJSON.decode(RoomRoster.self, from: envelope.body) else { return }
            self.snapshotLock.lock()
            self.rosterSnapshot = roster
            self.snapshotLock.unlock()
            self.emit(.rosterChanged(roster))

        case RoomControlTag.bye:
            let bye = try? RoomJSON.decode(RoomBye.self, from: envelope.body)
            self.end(bye?.reason == .kicked ? .kicked : .closed)

        default:
            break
        }
    }

    func connectionLost(broken: Bool)
    {
        switch self.state
        {
        case .connecting:
            self.end(broken ? .broken : .unreachable)

        case .joined:
            guard self.configuration.rejoinWindow > 0, self.token != nil, !broken else {
                self.end(broken ? .broken : .lost)
                return
            }
            self.rejoinDeadline = Date().addingTimeInterval(self.configuration.rejoinWindow)
            self.setStatus(.reconnecting)
            self.emit(.interrupted)
            self.scheduleRetry()

        case .reconnecting:
            self.scheduleRetry()

        case .idle, .ended:
            break
        }
    }

    func scheduleRetry()
    {
        self.attempt += 1
        let attempt = self.attempt
        let delay = self.usesRelay ? self.relayRetry.nextDelay() : self.retryInterval
        let remaining = self.rejoinDeadline?.timeIntervalSinceNow ?? 0
        self.queue.asyncAfter(deadline: .now() + max(0, min(delay, remaining))) { [weak self] in
            guard let self = self, self.attempt == attempt, self.state == .reconnecting, self.link == nil else { return }
            guard let deadline = self.rejoinDeadline, Date() < deadline else {
                self.end(.lost)
                return
            }
            self.connect()
        }
    }

    func dropLink()
    {
        guard let link = self.link else { return }
        self.link = nil
        link.onEvent = nil
        link.close()
    }

    func tearDown()
    {
        self.dropLink()
        self.attempt += 1
    }

    func end(_ reason: RoomEndReason)
    {
        self.tearDown()
        self.token = nil
        self.rejoinDeadline = nil
        self.relayRetry.reset()
        self.setStatus(.ended(reason))
        self.emit(.ended(reason))
    }
}
