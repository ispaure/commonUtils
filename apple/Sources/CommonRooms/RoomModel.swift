//
//  RoomModel.swift
//  CommonRooms
//
//  The values a room is described with: its configuration, players, phases, and why a
//  guest was refused or a room ended.
//
//  Legacy-safe: Foundation only.
//

import Foundation

/// How a room is set up. Every device of one app uses the same values for `serviceType`,
/// `urlScheme` and `appID`; the rest can differ per room.
public struct RoomConfiguration
{
    /// The Bonjour service type, e.g. "_bobmorane._tcp". The app's Info.plist must list it
    /// under NSBonjourServices.
    public var serviceType: String
    /// The invite links' URL scheme, e.g. "bobmorane". The app registers it in
    /// CFBundleURLTypes to open invites from the camera.
    public var urlScheme: String
    /// Names the game, so a room only admits the same game (e.g. "bobmorane.trivia").
    public var appID: String
    /// The version of the app's own messages; each side sees the other's and decides.
    public var appProtocol: Int
    /// The most players in the room, the host included.
    public var maxPlayers: Int
    /// Who may join.
    public var access: RoomAccess
    /// How long a dropped player's seat is kept for them (a phone that slept). 0 frees it at once.
    public var rejoinWindow: TimeInterval
    /// Whether new players may join after the host started the game. Returning players
    /// (with their resume token) always may.
    public var allowsLateJoin: Bool
    /// The largest message accepted, in bytes.
    public var maximumMessageSize: Int
    /// Optional features this build supports; each side learns which ones both have.
    public var capabilities: Set<String>
    /// Also use peer-to-peer Wi-Fi (AWDL) between Apple devices with no shared network.
    public var includesPeerToPeer: Bool
    /// How long a guest waits for the host's welcome before giving up.
    public var connectTimeout: TimeInterval

    public init(serviceType: String, urlScheme: String, appID: String, appProtocol: Int = 1,
                maxPlayers: Int = 8, access: RoomAccess = .open, rejoinWindow: TimeInterval = 120,
                allowsLateJoin: Bool = false, maximumMessageSize: Int = RoomProtocol.defaultMaximumMessageSize,
                capabilities: Set<String> = [], includesPeerToPeer: Bool = true, connectTimeout: TimeInterval = 12)
    {
        self.serviceType = serviceType
        self.urlScheme = urlScheme
        self.appID = appID
        self.appProtocol = appProtocol
        self.maxPlayers = max(1, min(255, maxPlayers))
        self.access = access
        self.rejoinWindow = max(0, rejoinWindow)
        self.allowsLateJoin = allowsLateJoin
        self.maximumMessageSize = maximumMessageSize
        self.capabilities = capabilities
        self.includesPeerToPeer = includesPeerToPeer
        self.connectTimeout = connectTimeout
    }
}

/// Who may join a room.
public enum RoomAccess: String, Codable
{
    /// Anyone who finds the room nearby. A guest with an invite must still have the right key
    /// (an old invite is refused).
    case open
    /// Only guests with the invite (its key).
    case inviteOnly = "invite"
}

/// Where the game is. The host moves it on; guests follow.
public enum RoomPhase: String, Codable
{
    case lobby
    case playing
    case finished
}

/// One seat in the room. Seat 0 is the host.
public struct RoomPlayer: Codable, Equatable
{
    public var seat: Int
    public var name: String
    /// False while the player's device is away (it slept) and its seat is held.
    public var isConnected: Bool
    /// The player's own values from their hello (an avatar, a colour…).
    public var attributes: [String: String]
    /// The features both this player's build and the host's support.
    public var capabilities: [String]
    /// The player's app message version.
    public var appProtocol: Int

    public var isHost: Bool { return self.seat == 0 }

    public init(seat: Int, name: String, isConnected: Bool = true, attributes: [String: String] = [:],
                capabilities: [String] = [], appProtocol: Int = 1)
    {
        self.seat = seat
        self.name = name
        self.isConnected = isConnected
        self.attributes = attributes
        self.capabilities = capabilities
        self.appProtocol = appProtocol
    }
}

/// Why the host refused a guest. `code` is for programs (the guest shows its own text for
/// known codes); `message` is the host's text, shown for `.custom`.
public struct RoomRejection: Codable, Equatable, Error
{
    public enum Code: String, Codable
    {
        case full
        case started
        case inviteRequired = "invite-required"
        case staleInvite = "stale-invite"
        case otherGame = "other-game"
        case protocolMismatch = "protocol"
        case custom
    }

    public var code: Code
    public var message: String?

    public init(_ code: Code, message: String? = nil)
    {
        self.code = code
        self.message = message
    }

    public init(from decoder: Decoder) throws
    {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let raw = try container.decode(String.self, forKey: .code)
        self.code = Code(rawValue: raw) ?? .custom
        self.message = try container.decodeIfPresent(String.self, forKey: .message)
    }
}

/// Why a player left or a guest's room ended.
public enum RoomEndReason: Equatable
{
    /// This side left (leave() or close()).
    case left
    /// The other side said goodbye: the guest left, or the host closed the room.
    case closed
    /// The host removed this player.
    case kicked
    /// The host refused to seat this guest.
    case rejected(RoomRejection)
    /// The room could not be reached.
    case unreachable
    /// The connection dropped and did not come back within the rejoin window.
    case lost
    /// The stream broke (a malformed frame) or the protocol was not followed.
    case broken
}

/// The reason sent in a goodbye.
enum RoomByeReason: String, Codable
{
    case left
    case kicked
    case closed
}

/// Where a room is: an address from an invite, or a Bonjour service from the nearby list.
public enum RoomEndpoint: Hashable
{
    case address(host: String, port: UInt16)
    case service(name: String, type: String, domain: String)
    case relay(RoomRelayTicket)

    public var description: String {
        switch self
        {
        case let .address(host, port): return "\(host):\(port)"
        case let .service(name, _, _): return name
        case .relay: return "Internet"
        }
    }
}

/// A room found nearby.
public struct RoomListing: Hashable
{
    /// The room's Bonjour name, which is also its title.
    public var name: String
    /// The room's advertised values: "v" (protocol), "a" (app), "m" (most players) and the
    /// app's own.
    public var attributes: [String: String]
    public var endpoint: RoomEndpoint

    public var id: String { return self.name }

    /// The app the room is for, if it says.
    public var appID: String? { return self.attributes["a"] }

    public init(name: String, attributes: [String: String], endpoint: RoomEndpoint)
    {
        self.name = name
        self.attributes = attributes
        self.endpoint = endpoint
    }
}

/// Bonjour names: one DNS label, at most 63 bytes of UTF-8.
public enum RoomServiceName
{
    public static let maximumByteCount = 63

    /// `name` cut to fit, on a character boundary, without trailing spaces or separators.
    public static func make(_ name: String) -> String
    {
        var result = ""
        var count = 0
        for character in name
        {
            let size = String(character).utf8.count
            if count + size > self.maximumByteCount { break }
            result.append(character)
            count += size
        }
        while let last = result.last, last == " " || last == "·" || last == "-" { result.removeLast() }
        return result.isEmpty ? "Room" : result
    }
}

// MARK: - Control messages (kind 0)

extension RoomEnvelope
{
    /// A control envelope with `value` as its JSON body (nil if it cannot be encoded).
    static func control<Value: Encodable>(_ tag: String, _ value: Value) -> Data?
    {
        guard let body = try? RoomJSON.encode(value) else { return nil }
        return RoomEnvelope(kind: .control, seat: 0, tag: tag, body: body).encoded()
    }
}

enum RoomControlTag
{
    static let challenge = "challenge"
    static let hello = "hello"
    static let welcome = "welcome"
    static let reject = "reject"
    static let roster = "roster"
    static let bye = "bye"
}

/// Host → guest, first thing on every connection.
struct RoomChallenge: Codable
{
    var `protocol`: Int
    var minProtocol: Int
    var app: String
    var appProtocol: Int
    var nonce: String
    var access: RoomAccess
    var capabilities: [String]
}

/// Guest → host, in answer to the challenge.
struct RoomHello: Codable
{
    var `protocol`: Int
    var minProtocol: Int
    var app: String
    var appProtocol: Int
    var name: String
    /// RoomProof of the invite key, or absent (joined from the nearby list or by address).
    var proof: String?
    /// The token from an earlier welcome, to take back the same seat.
    var resume: String?
    var capabilities: [String]
    var attributes: [String: String]
}

/// Host → guests whenever the room changes, and inside the welcome.
public struct RoomRoster: Codable, Equatable
{
    public var name: String
    public var phase: RoomPhase
    public var maxPlayers: Int
    /// The room's values the host sets (the game's settings, the system…).
    public var attributes: [String: String]
    public var players: [RoomPlayer]

    public init(name: String, phase: RoomPhase, maxPlayers: Int, attributes: [String: String], players: [RoomPlayer])
    {
        self.name = name
        self.phase = phase
        self.maxPlayers = maxPlayers
        self.attributes = attributes
        self.players = players
    }

    public func player(seat: Int) -> RoomPlayer?
    {
        return self.players.first(where: { $0.seat == seat })
    }
}

/// Host → guest when it is seated.
struct RoomWelcome: Codable
{
    var `protocol`: Int
    var seat: Int
    var resume: String
    /// The host's IPv4 address, for apps that open a second connection (Sarahmon's GBA cable).
    var address: String?
    var capabilities: [String]
    var roster: RoomRoster
}

struct RoomBye: Codable
{
    var reason: RoomByeReason
}
