import Foundation

/// The routing ID is public. The remainder is the invitation's end-to-end key and stays on the devices.
public struct RoomRelayTicket: Hashable, CustomStringConvertible, CustomDebugStringConvertible {
    let room: Data
    let secret: Data

    public init() {
        var random = SystemRandomNumberGenerator()
        let bytes = Data((0..<48).map { _ in UInt8.random(in: .min ... .max, using: &random) })
        self.room = Data(bytes.prefix(16))
        self.secret = Data(bytes.suffix(32))
    }

    public init?(token: String) {
        guard token.count == 65, token.first == "o",
              let bytes = Self.decode(String(token.dropFirst())), bytes.count == 48 else { return nil }
        self.room = Data(bytes.prefix(16))
        self.secret = Data(bytes.suffix(32))
        guard self.token == token else { return nil }
    }

    public var token: String { "o" + Self.encode(self.room + self.secret) }
    public var description: String { "RoomRelayTicket(redacted)" }
    public var debugDescription: String { self.description }
    var roomID: String { RoomProof.hex(self.room) }

    public func url(scheme: String, webPage: URL? = nil) -> URL {
        var components = webPage.flatMap { URLComponents(url: $0, resolvingAgainstBaseURL: false) } ?? URLComponents()
        if webPage == nil {
            components.scheme = scheme
            components.host = "invite"
            components.path = "/"
        }
        components.fragment = self.token
        return components.url!
    }

    static func encode(_ data: Data) -> String {
        data.base64EncodedString().replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
    }

    static func decode(_ value: String) -> Data? {
        let padding = String(repeating: "=", count: (4 - value.count % 4) % 4)
        let base64 = value.replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        return Data(base64Encoded: base64 + padding)
    }
}

/// A short initial retry, then bounded exponential backoff with jitter.
struct RoomRetrySchedule {
    private var interval: TimeInterval = 0.5

    mutating func nextDelay() -> TimeInterval {
        let delay = self.interval * Double.random(in: 0.8...1.2)
        self.interval = min(self.interval * 2, 6)
        return delay
    }

    mutating func reset() { self.interval = 0.5 }
}
