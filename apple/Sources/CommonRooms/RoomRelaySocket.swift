#if !COMMONUTILS_LEGACY_IOS
import Foundation

@available(iOS 13.0, macOS 10.15, *)
enum RoomRelayError: Error {
    case unavailable
    case protocolError
}

@available(iOS 13.0, macOS 10.15, *)
final class RoomRelaySocket {
    static let packetLimit = 32_768
    private static let session = URLSession(configuration: .ephemeral)

    private let task: URLSessionWebSocketTask
    private let queue: DispatchQueue
    private var routeTimeout: DispatchWorkItem?
    private var heartbeat: DispatchWorkItem?
    private var ended = false
    var onPacket: ((Data) -> Void)?
    var onClose: ((Error?) -> Void)?

    init(relay: URL, ticket: RoomRelayTicket, queue: DispatchQueue) {
        self.queue = queue
        self.task = Self.session.webSocketTask(with: relay.appendingPathComponent("v1").appendingPathComponent(ticket.roomID))
        self.task.maximumMessageSize = Self.packetLimit
    }

    func start(route: String, onReady: @escaping () -> Void) {
        let timeout = DispatchWorkItem { [weak self] in self?.finish(RoomRelayError.unavailable) }
        self.routeTimeout = timeout
        self.queue.asyncAfter(deadline: .now() + 10, execute: timeout)
        self.onPacket = { [weak self] packet in
            guard let self else { return }
            guard packet == Data("OK\n".utf8) else {
                self.finish(RoomRelayError.unavailable)
                return
            }
            self.routeTimeout?.cancel()
            self.routeTimeout = nil
            self.onPacket = nil
            self.scheduleHeartbeat()
            onReady()
        }
        self.task.resume()
        self.write(Data("CATCADE1 \(route)\n".utf8))
        self.read()
    }

    func write(_ packet: Data, then: (() -> Void)? = nil) {
        guard !self.ended else { return }
        self.task.send(.data(packet)) { [weak self] error in
            guard let self else { return }
            self.queue.async {
                guard !self.ended else { return }
                if let error {
                    self.finish(error)
                } else {
                    then?()
                }
            }
        }
    }

    func finish(_ error: Error? = nil) {
        guard !self.ended else { return }
        self.ended = true
        self.routeTimeout?.cancel()
        self.heartbeat?.cancel()
        self.task.cancel(with: .normalClosure, reason: nil)
        let notify = self.onClose
        self.onClose = nil
        self.onPacket = nil
        notify?(error)
    }

    private func read() {
        guard !self.ended else { return }
        self.task.receive { [weak self] result in
            guard let self else { return }
            self.queue.async {
                guard !self.ended else { return }
                switch result {
                case .success(.data(let bytes)):
                    self.onPacket?(bytes)
                    self.read()
                case .failure(let error):
                    self.finish(error)
                default:
                    self.finish(RoomRelayError.protocolError)
                }
            }
        }
    }

    private func scheduleHeartbeat() {
        let ping = DispatchWorkItem { [weak self] in
            guard let self, !self.ended else { return }
            let timeout = DispatchWorkItem { [weak self] in self?.finish(RoomRelayError.unavailable) }
            self.heartbeat = timeout
            self.queue.asyncAfter(deadline: .now() + 4, execute: timeout)
            self.task.sendPing { [weak self] error in
                guard let self else { return }
                self.queue.async {
                    guard !self.ended else { return }
                    timeout.cancel()
                    if let error { self.finish(error) } else { self.scheduleHeartbeat() }
                }
            }
        }
        self.heartbeat = ping
        self.queue.asyncAfter(deadline: .now() + 8, execute: ping)
    }
}
#endif
