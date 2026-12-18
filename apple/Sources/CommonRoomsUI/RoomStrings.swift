//
//  RoomStrings.swift
//  CommonRoomsUI
//
//  Every word the room screens show. English by default; an app in another language
//  copies `RoomStrings.english` and replaces what it needs (or builds its own), and the
//  same strings serve the SwiftUI and the UIKit screens.
//
//  Legacy-safe: Foundation only.
//

import Foundation
#if canImport(CommonRooms)
import CommonRooms
#endif

public struct RoomStrings
{
    // Choosing
    public var hostRoom = "Host a Room"
    public var yourName = "Your name"
    public var namePlaceholder = "Name"
    public var nearbyRooms = "Nearby rooms"
    public var searching = "Looking for rooms…"
    public var scanInvite = "Scan Invite QR Code"
    public var scanTitle = "Scan Invite"
    public var pasteInvite = "Paste Invite"
    public var pasteFailed = "Copy an invite link (or an address like 192.168.1.4:4242) first."
    public var enterAddress = "Enter Address"
    public var addressPlaceholder = "192.168.1.4:4242"
    public var addressInvalid = "That isn't an invite or an address like 192.168.1.4:4242."
    public var join = "Join"
    public var joinInvite: (String) -> String = { "Join \($0)" }
    public var sameNetworkHint = "Everyone needs to be on the same Wi-Fi, or on the host's Personal Hotspot."

    // Hosting
    public var yourRoom = "Your room"
    public var opening = "Opening a room…"
    public var scanHint = "Others can scan this code with their camera, or pick your room in their nearby list."
    public var noNetwork = "Connect to Wi-Fi or turn on Personal Hotspot so others can join."
    public var shareInvite = "Share Invite"
    public var players = "Players"
    public var playerCount: (Int, Int) -> String = { count, most in "\(count) of \(most)" }
    public var hostBadge = "Host"
    public var youBadge = "You"
    public var awayBadge = "Away"
    public var remove = "Remove"
    public var start = "Start"
    public var waitingForPlayers = "Waiting for players to join…"
    public var closeRoom = "Close Room"
    public var hostFailed = "Could not open a room."

    // Joining
    public var joining: (String) -> String = { "Joining \($0)…" }
    public var reconnecting: (String) -> String = { "Reconnecting to \($0)…" }
    public var waitingForHost = "Waiting for the host to start…"
    public var leave = "Leave"
    public var cancel = "Cancel"
    public var done = "Done"
    public var cameraUnavailable = "Allow camera access in Settings to scan an invite."

    // Why a room ended
    public var roomClosed = "The host closed the room."
    public var kicked = "The host removed you from the room."
    public var unreachable = "Couldn't reach that room. Make sure both devices are on the same Wi-Fi."
    public var lost = "Lost the connection to the room."
    public var broken = "The connection to the room broke."
    public var roomFull = "That room is full."
    public var alreadyStarted = "That game has already started."
    public var inviteRequired = "That room needs its invite: scan its QR code."
    public var staleInvite = "That invite is for an older room. Scan the new QR code."
    public var otherGame = "That room is playing a different game."
    public var otherVersion = "That room uses another version of the app. Update both devices."
    public var refused = "The room didn't let you in."

    // Results
    public var results = "Results"
    public var winner = "Winner"
    public var tie = "Tie"
    public var finalStandings = "Final standings"
    public var points: (Int) -> String = { $0 == 1 || $0 == -1 ? "\($0) point" : "\($0) points" }
    public var playAgain = "Play Again"

    public init() {}

    public static let english = RoomStrings()

    /// What to tell the player when a room ends this way; nil when they left themselves.
    public func message(for reason: RoomEndReason) -> String?
    {
        switch reason
        {
        case .left: return nil
        case .closed: return self.roomClosed
        case .kicked: return self.kicked
        case .unreachable: return self.unreachable
        case .lost: return self.lost
        case .broken: return self.broken
        case .rejected(let rejection): return self.message(for: rejection)
        }
    }

    public func message(for rejection: RoomRejection) -> String
    {
        switch rejection.code
        {
        case .full: return self.roomFull
        case .started: return self.alreadyStarted
        case .inviteRequired: return self.inviteRequired
        case .staleInvite: return self.staleInvite
        case .otherGame: return self.otherGame
        case .protocolMismatch: return self.otherVersion
        case .custom: return rejection.message ?? self.refused
        }
    }
}
