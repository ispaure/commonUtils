//
//  RoomStandings.swift
//  CommonRoomsUI
//
//  Final standings from the players' scores: ranked best first, players with the same
//  score share a rank (1, 1, 3), and everyone ranked first wins (more than one is a tie).
//  The host can send its scores as a message so every device shows the same result.
//
//  Legacy-safe: Foundation only.
//

import Foundation

/// One player's final score.
public struct RoomScore: Codable, Equatable
{
    public var seat: Int
    public var name: String
    public var score: Int
    /// An optional line under the name ("7 right answers").
    public var detail: String?

    public init(seat: Int, name: String, score: Int, detail: String? = nil)
    {
        self.seat = seat
        self.name = name
        self.score = score
        self.detail = detail
    }
}

public struct RoomStandings: Equatable
{
    public struct Entry: Equatable
    {
        /// 1 for the best; tied players share a rank.
        public var rank: Int
        public var seat: Int
        public var name: String
        public var score: Int
        public var detail: String?

        public var isWinner: Bool { return self.rank == 1 }
    }

    /// Best first; equal scores in seat order.
    public let entries: [Entry]

    /// - Parameter lowerIsBetter: for games scored by time or strokes.
    public init(scores: [RoomScore], lowerIsBetter: Bool = false)
    {
        let sorted = scores.sorted { a, b in
            if a.score != b.score { return lowerIsBetter ? a.score < b.score : a.score > b.score }
            return a.seat < b.seat
        }
        var entries: [Entry] = []
        for (index, score) in sorted.enumerated()
        {
            let rank: Int
            if let previous = entries.last, previous.score == score.score { rank = previous.rank } else { rank = index + 1 }
            entries.append(Entry(rank: rank, seat: score.seat, name: score.name, score: score.score, detail: score.detail))
        }
        self.entries = entries
    }

    /// Everyone ranked first.
    public var winners: [Entry] { return self.entries.filter { $0.isWinner } }

    /// The one winner, unless it is a tie (or nobody played).
    public var winner: Entry? { return self.winners.count == 1 ? self.winners[0] : nil }

    public var isTie: Bool { return self.winners.count > 1 }
}
