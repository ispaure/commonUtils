//
//  RoomSeating.swift
//  CommonRooms
//
//  Who sits where: the host's bookkeeping of seats, resume tokens and held seats, kept
//  apart from the network so it can be tested on its own. RoomHost owns one.
//
//  Legacy-safe: Foundation only.
//

import Foundation

public struct RoomSeating
{
    /// The result of seating a guest.
    public enum Admission: Equatable
    {
        /// A new seat, with the token that takes it back after a drop.
        case seated(RoomPlayer, token: String)
        /// The guest's own held seat, back again.
        case resumed(RoomPlayer, token: String)

        public var player: RoomPlayer {
            switch self
            {
            case let .seated(player, _), let .resumed(player, _): return player
            }
        }

        public var token: String {
            switch self
            {
            case let .seated(_, token), let .resumed(_, token): return token
            }
        }
    }

    public let maxPlayers: Int
    /// Every seated player, host first, by seat.
    public private(set) var players: [RoomPlayer]
    private var tokens: [Int: String] = [:]
    private var heldUntil: [Int: Date] = [:]

    public init(host: RoomPlayer, maxPlayers: Int)
    {
        var host = host
        host.seat = 0
        host.isConnected = true
        self.maxPlayers = max(1, maxPlayers)
        self.players = [host]
    }

    public func player(seat: Int) -> RoomPlayer?
    {
        return self.players.first(where: { $0.seat == seat })
    }

    /// Guests, not the host.
    public var guests: [RoomPlayer] { return self.players.filter { !$0.isHost } }

    public var isFull: Bool { return self.players.count >= self.maxPlayers }

    /// The seat a resume token belongs to.
    public func seat(resumeToken token: String) -> Int?
    {
        guard !token.isEmpty else { return nil }
        return self.tokens.first(where: { $0.value == token })?.key
    }

    /// When a held seat is given up, if it is held.
    public func heldUntil(seat: Int) -> Date?
    {
        return self.heldUntil[seat]
    }

    /// Seats a guest. A valid `resume` token gives back that guest's seat (even when the room
    /// is full or playing); otherwise `allowsNewPlayers` (false once the game started, unless
    /// late joins are allowed) and the free seats decide.
    public mutating func admit(name: String, attributes: [String: String] = [:], capabilities: [String] = [],
                               appProtocol: Int = 1, resume: String? = nil, allowsNewPlayers: Bool = true) -> Result<Admission, RoomRejection>
    {
        if let resume = resume, let seat = self.seat(resumeToken: resume),
           let index = self.players.firstIndex(where: { $0.seat == seat })
        {
            self.players[index].isConnected = true
            self.players[index].name = name
            self.players[index].attributes = attributes
            self.players[index].capabilities = capabilities
            self.players[index].appProtocol = appProtocol
            self.heldUntil[seat] = nil
            return .success(.resumed(self.players[index], token: resume))
        }

        guard allowsNewPlayers else { return .failure(RoomRejection(.started)) }
        guard let seat = (1..<max(2, self.maxPlayers)).first(where: { self.player(seat: $0) == nil }), !self.isFull else {
            return .failure(RoomRejection(.full))
        }

        let player = RoomPlayer(seat: seat, name: name, isConnected: true, attributes: attributes,
                                capabilities: capabilities, appProtocol: appProtocol)
        let token = RoomProof.randomHex(byteCount: 16)
        self.players.append(player)
        self.players.sort { $0.seat < $1.seat }
        self.tokens[seat] = token
        return .success(.seated(player, token: token))
    }

    /// The player's connection dropped: hold the seat until `deadline`.
    @discardableResult
    public mutating func interrupt(seat: Int, until deadline: Date) -> RoomPlayer?
    {
        guard seat != 0, let index = self.players.firstIndex(where: { $0.seat == seat }) else { return nil }
        self.players[index].isConnected = false
        self.heldUntil[seat] = deadline
        return self.players[index]
    }

    /// Gives up every held seat whose deadline passed, and returns their players.
    public mutating func expire(now: Date) -> [RoomPlayer]
    {
        let expired = self.heldUntil.filter { $0.value <= now }.map { $0.key }.sorted()
        return expired.compactMap { self.remove(seat: $0) }
    }

    /// Frees a guest's seat (it left or was removed). The host's seat stays.
    @discardableResult
    public mutating func remove(seat: Int) -> RoomPlayer?
    {
        guard seat != 0, let index = self.players.firstIndex(where: { $0.seat == seat }) else { return nil }
        self.tokens[seat] = nil
        self.heldUntil[seat] = nil
        return self.players.remove(at: index)
    }

    /// Changes the host's name or values.
    public mutating func updateHost(name: String, attributes: [String: String])
    {
        self.players[0].name = name
        self.players[0].attributes = attributes
    }
}
