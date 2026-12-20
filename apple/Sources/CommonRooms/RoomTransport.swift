//
//  RoomTransport.swift
//  CommonRooms
//
//  What RoomHost and RoomGuest need from the network: a link that carries whole payloads
//  both ways, a listener that hands over incoming links, and a way to open a link to an
//  endpoint. The real ones use Network.framework (RoomNetworkTransport.swift); the loopback
//  ones here run a room inside one process, for tests and previews.
//
//  Every callback of a link or listener arrives on the queue it was started on.
//
//  Legacy-safe: Foundation only.
//

import Foundation

/// What happens on a link.
public enum RoomLinkEvent
{
    /// The connection is open.
    case ready
    /// The other side cannot be reached yet (no route); the link keeps trying until closed.
    case waiting
    /// One whole payload (an envelope) arrived.
    case received(Data)
    /// The connection ended; no more events follow. A nil error means a clean close.
    case closed(Error?)
}

/// A connection carrying framed payloads.
public protocol RoomLink: AnyObject
{
    /// Set before `start(queue:)`.
    var onEvent: ((RoomLinkEvent) -> Void)? { get set }
    /// True once this link has authenticated the invitation end to end.
    var hasAuthenticatedInvite: Bool { get }
    func start(queue: DispatchQueue)
    /// Sends one payload (the link frames it). Sends after `close()` are dropped.
    func send(_ payload: Data)
    /// Closes the link once what was sent is on its way. Sends a final `.closed`.
    func close()
}

public extension RoomLink {
    var hasAuthenticatedInvite: Bool { false }
}

public enum RoomListenerEvent
{
    /// Listening on this port, or 0 when only the relay is ready.
    case ready(port: UInt16)
    /// A guest connected.
    case link(RoomLink)
    /// The listener stopped (iOS stops them while the app is suspended).
    case failed(Error)
}

/// Accepts incoming links and advertises the room.
public protocol RoomListener: AnyObject
{
    var onEvent: ((RoomListenerEvent) -> Void)? { get set }
    var relayTicket: RoomRelayTicket? { get }
    func start(queue: DispatchQueue)
    func stop()
}

public extension RoomListener {
    var relayTicket: RoomRelayTicket? { nil }
}

final class UnavailableRoomLink: RoomLink {
    var onEvent: ((RoomLinkEvent) -> Void)?
    func start(queue: DispatchQueue) {
        queue.async { [weak self] in self?.onEvent?(.closed(RoomTransportError.unreachable("Internet"))) }
    }
    func send(_ payload: Data) {}
    func close() { self.onEvent = nil }
}

/// Makes the network pieces for a room. `RoomNetworkTransport` is the real one.
public protocol RoomTransport
{
    /// A listener on `port` (nil: any free port), advertised as `serviceName` with `txt`.
    func makeListener(configuration: RoomConfiguration, port: UInt16?, serviceName: String,
                      txt: [String: String]) throws -> RoomListener
    /// A link to `endpoint`, not yet started.
    func makeLink(to endpoint: RoomEndpoint, configuration: RoomConfiguration) -> RoomLink
}

public enum RoomTransportError: Error, Equatable
{
    case unreachable(String)
    case portInUse(UInt16)
}

// MARK: - Loopback

/// An in-process network: hosts listen on loopback ports, guests connect by address.
/// Bytes go through real framing and arrive in uneven pieces, as over TCP.
public final class RoomLoopbackTransport: RoomTransport
{
    private let lock = NSLock()
    private var listeners: [UInt16: LoopbackListener] = [:]
    private var nextPort: UInt16 = 40000
    /// Splits every delivery into pieces of at most this many bytes (1 tests the decoder hard).
    public var chunkSize: Int

    public init(chunkSize: Int = 7)
    {
        self.chunkSize = max(1, chunkSize)
    }

    public func makeListener(configuration: RoomConfiguration, port: UInt16?, serviceName: String,
                             txt: [String: String]) throws -> RoomListener
    {
        self.lock.lock()
        defer { self.lock.unlock() }
        let chosen: UInt16
        if let port = port
        {
            if let existing = self.listeners[port], existing.isActive { throw RoomTransportError.portInUse(port) }
            chosen = port
        }
        else
        {
            self.nextPort += 1
            chosen = self.nextPort
        }
        let listener = LoopbackListener(port: chosen, transport: self, maximumSize: configuration.maximumMessageSize)
        self.listeners[chosen] = listener
        return listener
    }

    public func makeLink(to endpoint: RoomEndpoint, configuration: RoomConfiguration) -> RoomLink
    {
        return LoopbackLink(transport: self, target: endpoint, maximumSize: configuration.maximumMessageSize)
    }

    /// Stops a listener as iOS does when the app is suspended (the room may reopen on its port).
    public func suspendListener(port: UInt16)
    {
        self.listener(port: port)?.fail()
    }

    /// Drops every link of the listener on `port` without a goodbye, as when a phone sleeps.
    public func dropLinks(port: UInt16)
    {
        self.listener(port: port)?.dropLinks()
    }

    func listener(port: UInt16) -> LoopbackListener?
    {
        self.lock.lock()
        defer { self.lock.unlock() }
        return self.listeners[port]
    }

    func connect(_ guest: LoopbackLink, to endpoint: RoomEndpoint) -> Bool
    {
        guard case let .address(_, port) = endpoint, let listener = self.listener(port: port), listener.isActive else { return false }
        return listener.accept(guest)
    }
}

final class LoopbackListener: RoomListener
{
    var onEvent: ((RoomListenerEvent) -> Void)?
    let port: UInt16
    private weak var transport: RoomLoopbackTransport?
    private let maximumSize: Int
    private var queue: DispatchQueue?
    private let lock = NSLock()
    private var active = false
    private var accepted: [LoopbackLink] = []

    init(port: UInt16, transport: RoomLoopbackTransport, maximumSize: Int)
    {
        self.port = port
        self.transport = transport
        self.maximumSize = maximumSize
    }

    var isActive: Bool {
        self.lock.lock()
        defer { self.lock.unlock() }
        return self.active
    }

    func start(queue: DispatchQueue)
    {
        self.lock.lock()
        self.queue = queue
        self.active = true
        self.lock.unlock()
        queue.async { self.onEvent?(.ready(port: self.port)) }
    }

    func stop()
    {
        self.lock.lock()
        self.active = false
        self.lock.unlock()
    }

    func fail()
    {
        self.lock.lock()
        let wasActive = self.active
        self.active = false
        let queue = self.queue
        self.lock.unlock()
        guard wasActive, let target = queue else { return }
        target.async { self.onEvent?(.failed(RoomTransportError.unreachable("suspended"))) }
    }

    func dropLinks()
    {
        self.lock.lock()
        let links = self.accepted
        self.accepted.removeAll()
        self.lock.unlock()
        for link in links { link.drop() }
    }

    func accept(_ guest: LoopbackLink) -> Bool
    {
        self.lock.lock()
        guard self.active, let queue = self.queue, let transport = self.transport else {
            self.lock.unlock()
            return false
        }
        let hostSide = LoopbackLink(transport: transport, target: nil, maximumSize: self.maximumSize)
        hostSide.peer = guest
        guest.peer = hostSide
        self.accepted.append(hostSide)
        self.lock.unlock()
        queue.async { self.onEvent?(.link(hostSide)) }
        return true
    }
}

final class LoopbackLink: RoomLink
{
    var onEvent: ((RoomLinkEvent) -> Void)?
    weak var peer: LoopbackLink?
    private weak var transport: RoomLoopbackTransport?
    private let target: RoomEndpoint?
    private var queue: DispatchQueue?
    private var decoder: RoomFrameDecoder
    private var isClosed = false
    private var isStarted = false
    private var inbox: [Data] = []
    private let lock = NSLock()

    init(transport: RoomLoopbackTransport, target: RoomEndpoint?, maximumSize: Int)
    {
        self.transport = transport
        self.target = target
        self.decoder = RoomFrameDecoder(maximumSize: maximumSize)
    }

    func start(queue: DispatchQueue)
    {
        self.lock.lock()
        self.queue = queue
        self.isStarted = true
        let early = self.inbox
        self.inbox.removeAll()
        self.lock.unlock()

        if let target = self.target
        {
            // Guest side: knock on the listener.
            queue.async {
                guard let transport = self.transport, transport.connect(self, to: target) else {
                    self.finish(RoomTransportError.unreachable(target.description))
                    return
                }
                self.onEvent?(.ready)
            }
        }
        else
        {
            queue.async { self.onEvent?(.ready) }
        }
        for bytes in early { self.deliver(bytes) }
    }

    func send(_ payload: Data)
    {
        self.lock.lock()
        let closed = self.isClosed
        self.lock.unlock()
        guard !closed, let peer = self.peer else { return }
        let frame = RoomFraming.frame(payload)
        let size = self.transport?.chunkSize ?? 7
        var offset = 0
        while offset < frame.count
        {
            let end = min(frame.count, offset + size)
            peer.deliver(frame.subdata(in: offset..<end))
            offset = end
        }
    }

    func close()
    {
        let peer = self.peer
        self.finish(nil)
        peer?.remoteClosed()
    }

    /// The connection vanishes on both sides without a clean close.
    func drop()
    {
        let peer = self.peer
        self.finish(RoomTransportError.unreachable("dropped"))
        peer?.finish(RoomTransportError.unreachable("dropped"))
    }

    fileprivate func deliver(_ bytes: Data)
    {
        self.lock.lock()
        guard !self.isClosed else {
            self.lock.unlock()
            return
        }
        guard self.isStarted, let queue = self.queue else {
            self.inbox.append(bytes)
            self.lock.unlock()
            return
        }
        self.lock.unlock()
        queue.async {
            do
            {
                for payload in try self.decoder.append(bytes)
                {
                    self.onEvent?(.received(payload))
                }
            }
            catch
            {
                self.finish(error)
            }
        }
    }

    private func remoteClosed()
    {
        // Let what was already delivered arrive first.
        self.lock.lock()
        let queue = self.queue
        self.lock.unlock()
        if let queue = queue
        {
            queue.async { self.finish(nil) }
        }
        else
        {
            self.finish(nil)
        }
    }

    fileprivate func finish(_ error: Error?)
    {
        self.lock.lock()
        guard !self.isClosed else {
            self.lock.unlock()
            return
        }
        self.isClosed = true
        let queue = self.queue
        self.lock.unlock()
        let handler = { () -> Void in
            let event = self.onEvent
            self.onEvent = nil
            event?(.closed(error))
        }
        if let queue = queue { queue.async(execute: handler) } else { handler() }
    }
}
