#if !COMMONUTILS_LEGACY_IOS
import CryptoKit
import Foundation

/// A pair of device-generated challenges gives every direction of every connection a new key.
@available(iOS 13.0, macOS 10.15, *)
struct RoomRelayRecords {
    private let key: SymmetricKey
    private var sequence: UInt64 = 0

    init(ticket: RoomRelayTicket, app: String, hostChallenge: Data, guestChallenge: Data, fromHost: Bool) {
        let role = fromHost ? "host" : "guest"
        self.key = HKDF<SHA256>.deriveKey(inputKeyMaterial: SymmetricKey(data: ticket.secret),
                                         salt: ticket.room + hostChallenge + guestChallenge,
                                         info: Data("commonUtils relay records v1/\(role)/\(app)".utf8),
                                         outputByteCount: 32)
    }

    mutating func seal(_ data: Data) throws -> Data {
        let result = try AES.GCM.seal(data, using: self.key, authenticating: self.aad())
        guard let combined = result.combined else { throw RoomRelayError.protocolError }
        self.sequence += 1
        return combined
    }

    mutating func open(_ packet: Data) throws -> Data {
        let box = try AES.GCM.SealedBox(combined: packet)
        let data = try AES.GCM.open(box, using: self.key, authenticating: self.aad())
        self.sequence += 1
        return data
    }

    private func aad() -> Data {
        var counter = self.sequence.bigEndian
        return withUnsafeBytes(of: &counter) { Data($0) }
    }
}

@available(iOS 13.0, macOS 10.15, *)
final class RoomRelayLink: RoomLink {
    private static let chunkSize = 32_000
    private static let ready = Data([1])
    var onEvent: ((RoomLinkEvent) -> Void)?
    private(set) var hasAuthenticatedInvite = false

    private let relay: URL
    private let ticket: RoomRelayTicket
    private let app: String
    private let command: String
    private let isHost: Bool
    private let challenge = RoomRelayTicket().secret
    private let maxSize: Int
    private var socket: RoomRelaySocket?
    private var outbound: RoomRelayRecords?
    private var inbound: RoomRelayRecords?
    private var decoder: RoomFrameDecoder
    private var frames: [Data] = []
    private var bufferedBytes = 0
    private var offset = 0
    private var writing = false
    private var closing = false

    init(relay: URL, ticket: RoomRelayTicket, configuration: RoomConfiguration, joiningPeer: (key: String, id: String)? = nil) {
        self.relay = relay
        self.ticket = ticket
        self.app = configuration.appID
        self.maxSize = configuration.maximumMessageSize
        self.decoder = RoomFrameDecoder(maximumSize: configuration.maximumMessageSize)
        self.isHost = joiningPeer != nil
        if let peer = joiningPeer {
            self.command = "LINK \(ticket.roomID) \(peer.key) \(peer.id)"
        } else {
            self.command = "JOIN \(ticket.roomID)"
        }
    }

    func start(queue: DispatchQueue) {
        guard self.socket == nil, !self.closing else { return }
        let socket = RoomRelaySocket(relay: self.relay, ticket: self.ticket, queue: queue)
        self.socket = socket
        socket.onClose = { [weak self] error in
            guard let self else { return }
            self.closing = true
            self.socket = nil
            self.frames.removeAll()
            self.onEvent?(.closed(error))
        }
        socket.start(route: self.command) { [weak self, weak socket] in
            guard let self, let socket else { return }
            socket.onPacket = { [weak self] packet in self?.receive(packet) }
            socket.write(self.challenge)
        }
    }

    func send(_ payload: Data) {
        guard !self.closing, !payload.isEmpty, payload.count <= self.maxSize else { return }
        let frame = RoomFraming.frame(payload)
        guard self.bufferedBytes + frame.count <= self.maxSize * 2 + 8 else {
            self.socket?.finish(RoomRelayError.unavailable)
            return
        }
        self.frames.append(frame)
        self.bufferedBytes += frame.count
        self.pump()
    }

    func close() {
        self.closing = true
        if !self.hasAuthenticatedInvite || self.frames.isEmpty { self.socket?.finish() }
    }

    private func receive(_ packet: Data) {
        do {
            if self.inbound == nil {
                guard packet.count == self.challenge.count else { throw RoomRelayError.protocolError }
                let host = self.isHost ? self.challenge : packet
                let guest = self.isHost ? packet : self.challenge
                self.outbound = RoomRelayRecords(ticket: self.ticket, app: self.app, hostChallenge: host,
                                                 guestChallenge: guest, fromHost: self.isHost)
                self.inbound = RoomRelayRecords(ticket: self.ticket, app: self.app, hostChallenge: host,
                                                guestChallenge: guest, fromHost: !self.isHost)
                if let proof = try self.outbound?.seal(Self.ready) { self.socket?.write(proof) }
            } else if let data = try self.inbound?.open(packet) {
                if !self.hasAuthenticatedInvite {
                    guard data == Self.ready else { throw RoomRelayError.protocolError }
                    self.hasAuthenticatedInvite = true
                    self.onEvent?(.ready)
                    self.pump()
                } else {
                    for payload in try self.decoder.append(data) {
                        self.onEvent?(.received(payload))
                    }
                }
            }
        } catch {
            self.socket?.finish(RoomRelayError.protocolError)
        }
    }

    private func pump() {
        guard self.hasAuthenticatedInvite, !self.writing else { return }
        guard let frame = self.frames.first, let socket = self.socket else {
            if self.closing { self.socket?.finish() }
            return
        }
        let end = min(self.offset + Self.chunkSize, frame.count)
        do {
            let chunk = Data(frame[self.offset..<end])
            guard let packet = try self.outbound?.seal(chunk) else { throw RoomRelayError.protocolError }
            self.writing = true
            socket.write(packet) { [self] in
                if end == frame.count {
                    self.frames.removeFirst()
                    self.bufferedBytes -= frame.count
                    self.offset = 0
                } else {
                    self.offset = end
                }
                self.writing = false
                self.pump()
            }
        } catch {
            socket.finish(error)
        }
    }
}
#endif
