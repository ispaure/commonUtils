#if !COMMONUTILS_LEGACY_IOS
import Foundation

/// Hosts a single CommonRooms room on Bonjour and through a compatible secure WebSocket relay.
@available(iOS 13.0, macOS 10.15, *)
public struct RoomRelayTransport: RoomTransport {
    private let relay: URL
    private let ticket = RoomRelayTicket()
    private let registrationKey = RoomProof.randomHex(byteCount: 32)
    private let local = RoomNetworkTransport()

    public init?(url: URL) {
        guard url.scheme == "wss", url.host != nil, url.user == nil, url.password == nil,
              url.query == nil, url.fragment == nil, url.path.isEmpty || url.path == "/"
        else { return nil }
        self.relay = url
    }

    public func makeListener(configuration: RoomConfiguration, port: UInt16?, serviceName: String,
                             txt: [String: String]) throws -> RoomListener {
        return RoomRelayListener(relay: self.relay, ticket: self.ticket, registrationKey: self.registrationKey,
                                 configuration: configuration, local: { port in
            try self.local.makeListener(configuration: configuration, port: port, serviceName: serviceName, txt: txt)
        }, port: port)
    }

    public func makeLink(to endpoint: RoomEndpoint, configuration: RoomConfiguration) -> RoomLink {
        if case .relay(let ticket) = endpoint {
            return RoomRelayLink(relay: self.relay, ticket: ticket, configuration: configuration)
        }
        return self.local.makeLink(to: endpoint, configuration: configuration)
    }
}

@available(iOS 13.0, macOS 10.15, *)
private final class RoomRelayListener: RoomListener {
    var onEvent: ((RoomListenerEvent) -> Void)?
    var relayTicket: RoomRelayTicket? { self.relayReady ? self.ticket : nil }

    private let relay: URL
    private let ticket: RoomRelayTicket
    private let registrationKey: String
    private let configuration: RoomConfiguration
    private let makeLocal: (UInt16?) throws -> RoomListener

    private var queue: DispatchQueue?
    private var local: RoomListener?
    private var port: UInt16?
    private var localReady = false
    private var localFailed = false
    private var localRetry = RoomRetrySchedule()
    private var control: RoomRelaySocket?
    private var relayReady = false
    private var relayFailed = false
    private var relayRetry = RoomRetrySchedule()
    private var reported = false

    init(relay: URL, ticket: RoomRelayTicket, registrationKey: String, configuration: RoomConfiguration,
         local: @escaping (UInt16?) throws -> RoomListener, port: UInt16?) {
        self.relay = relay
        self.ticket = ticket
        self.registrationKey = registrationKey
        self.configuration = configuration
        self.makeLocal = local
        self.port = port == 0 ? nil : port
    }

    func start(queue: DispatchQueue) {
        self.queue = queue
        self.openLocal()
        self.openRelay()
    }

    func stop() {
        let queue = self.queue
        self.queue = nil
        self.local?.stop()
        self.local = nil
        let control = self.control
        self.control = nil
        control?.onClose = nil
        control?.onPacket = nil
        // RoomHost queues its goodbye before stopping its listeners.
        if let control {
            queue?.asyncAfter(deadline: .now() + 1) { control.finish() }
        }
    }

    private func openLocal() {
        guard let queue = self.queue else { return }
        do {
            let listener = try self.makeLocal(self.port)
            self.local = listener
            listener.onEvent = { [weak self, weak listener] event in
                guard let self, let listener, self.local === listener, self.queue != nil else { return }
                switch event {
                case .ready(let port):
                    self.port = port
                    self.localReady = true
                    self.localFailed = false
                    self.localRetry.reset()
                    self.publishState()
                case .link(let link):
                    self.onEvent?(.link(link))
                case .failed:
                    self.localDisconnected()
                }
            }
            listener.start(queue: queue)
        } catch {
            self.localDisconnected()
        }
    }

    private func localDisconnected() {
        self.localReady = false
        self.localFailed = true
        self.local?.stop()
        self.local = nil
        self.publishState()
        self.queue?.asyncAfter(deadline: .now() + self.localRetry.nextDelay()) { [weak self] in self?.openLocal() }
    }

    private func openRelay() {
        guard let queue = self.queue else { return }
        let control = RoomRelaySocket(relay: self.relay, ticket: self.ticket, queue: queue)
        self.control = control
        control.onClose = { [weak self, weak control] _ in
            guard let self, let control, self.control === control, let queue = self.queue else { return }
            self.control = nil
            self.relayReady = false
            self.relayFailed = true
            self.publishState()
            queue.asyncAfter(deadline: .now() + self.relayRetry.nextDelay()) { [weak self] in self?.openRelay() }
        }
        control.start(route: "HOST \(self.ticket.roomID) \(self.registrationKey)") { [weak self, weak control] in
            guard let self, let control, self.control === control else { return }
            control.onPacket = { [weak self] packet in self?.guest(packet) }
            self.relayReady = true
            self.relayFailed = false
            self.relayRetry.reset()
            self.publishState()
        }
    }

    private func guest(_ packet: Data) {
        guard self.queue != nil, packet.count == 39, let line = String(data: packet, encoding: .ascii),
              line.hasPrefix("GUEST "), line.hasSuffix("\n") else { return }
        let peer = String(line.dropFirst(6).dropLast())
        guard peer.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) else { return }
        self.onEvent?(.link(RoomRelayLink(relay: self.relay, ticket: self.ticket, configuration: self.configuration,
                                         joiningPeer: (self.registrationKey, peer))))
    }

    private func publishState() {
        if self.localReady || self.relayReady || self.reported {
            self.reported = true
            self.onEvent?(.ready(port: self.localReady ? self.port ?? 0 : 0))
        } else if self.localFailed && self.relayFailed {
            self.onEvent?(.failed(RoomRelayError.unavailable))
        }
    }
}
#endif
