//
//  RoomLobbyModel.swift
//  CommonRoomsUI
//
//  The SwiftUI face of RoomLobbyController: the same state, observable. The UIKit screens
//  use the controller directly, so both kinds of app share one lobby logic.
//
//  Modern only (iOS 17, Observation): compiled out with COMMONUTILS_LEGACY_IOS.
//

#if canImport(UIKit) && canImport(SwiftUI) && !COMMONUTILS_LEGACY_IOS
import SwiftUI
import Observation
#if canImport(CommonRooms)
import CommonRooms
#endif

@available(iOS 17.0, *)
@MainActor
@Observable
public final class RoomLobbyModel
{
    public let controller: RoomLobbyController

    public private(set) var state: RoomLobbyController.State
    public private(set) var roster: RoomRoster?
    public private(set) var invite: RoomInvite?
    public private(set) var rooms: [RoomListing]
    public private(set) var seat: Int?
    public private(set) var notice: String?
    public private(set) var pendingInvite: RoomInvite?
    public var playerName: String {
        didSet { if self.controller.playerName != self.playerName { self.controller.playerName = self.playerName } }
    }
    /// Whether the QR scanner sheet is up (see `roomScanner(_:)`).
    public var isScanning = false
    /// Why the last paste or typed address did not work.
    public var joinError: String?

    @ObservationIgnored private var observation: RoomObservation?

    public init(controller: RoomLobbyController)
    {
        self.controller = controller
        self.state = controller.state
        self.roster = controller.roster
        self.invite = controller.invite
        self.rooms = controller.rooms
        self.seat = controller.seat
        self.notice = controller.notice
        self.pendingInvite = controller.pendingInvite
        self.playerName = controller.playerName
        self.observation = controller.observe { [weak self] in
            MainActor.assumeIsolated { self?.pull() }
        }
    }

    private func pull()
    {
        let controller = self.controller
        if self.state != controller.state { self.state = controller.state }
        if self.roster != controller.roster { self.roster = controller.roster }
        if self.invite != controller.invite { self.invite = controller.invite }
        if self.rooms != controller.rooms { self.rooms = controller.rooms }
        if self.seat != controller.seat { self.seat = controller.seat }
        if self.notice != controller.notice { self.notice = controller.notice }
        if self.pendingInvite != controller.pendingInvite { self.pendingInvite = controller.pendingInvite }
        if self.playerName != controller.playerName { self.playerName = controller.playerName }
    }

    public var strings: RoomStrings { return self.controller.strings }
    public var isHost: Bool { return self.state == .opening || self.state == .hosting }
    public var players: [RoomPlayer] { return self.roster?.players ?? [] }
    public var canStart: Bool {
        guard self.isHost, let roster = self.roster, roster.phase == .lobby else { return false }
        return roster.players.filter { $0.isConnected }.count >= self.controller.minimumPlayers
    }
    public var maxPlayers: Int { return self.roster?.maxPlayers ?? self.controller.configuration.maxPlayers }

    public func startBrowsing() { self.controller.startBrowsing() }
    public func stopBrowsing() { self.controller.stopBrowsing() }
    public func hostRoom() { self.joinError = nil; self.controller.hostRoom() }
    public func join(_ listing: RoomListing) { self.joinError = nil; self.controller.join(listing) }
    public func join(_ invite: RoomInvite) { self.joinError = nil; self.controller.join(invite) }
    public func leave() { self.controller.leave() }
    public func kick(seat: Int) { self.controller.kick(seat: seat) }
    public func startGame() { self.controller.startGame() }
    public func canJoin(_ listing: RoomListing) -> Bool { return self.controller.canJoin(listing) }

    /// Joins the invite or address in `text`, or explains what is wrong with it.
    public func join(text: String, failure: String? = nil)
    {
        if self.controller.join(text: text)
        {
            self.joinError = nil
        }
        else
        {
            self.joinError = failure ?? self.strings.addressInvalid
        }
    }

    public func joinFromPasteboard()
    {
        self.join(text: UIPasteboard.general.string ?? "", failure: self.strings.pasteFailed)
    }

    /// A code from the scanner.
    public func scanned(_ code: String)
    {
        self.isScanning = false
        self.join(text: code)
    }
}
#endif
