import XCTest
@testable import CommonRooms

/// Collects events from any queue.
final class Recorder<Event>
{
    private let lock = NSLock()
    private var stored: [Event] = []
    var observation: RoomObservation?

    func add(_ event: Event)
    {
        self.lock.lock()
        self.stored.append(event)
        self.lock.unlock()
    }

    var events: [Event] {
        self.lock.lock()
        defer { self.lock.unlock() }
        return self.stored
    }
}

final class RoomSessionTests: XCTestCase
{
    var transport: RoomLoopbackTransport!

    override func setUp()
    {
        super.setUp()
        self.transport = RoomLoopbackTransport(chunkSize: 5)
    }

    func configuration(max: Int = 8, access: RoomAccess = .open, window: TimeInterval = 30, app: String = "test.trivia") -> RoomConfiguration
    {
        return RoomConfiguration(serviceType: "_test._tcp", urlScheme: "test", appID: app, maxPlayers: max,
                                 access: access, rejoinWindow: window, capabilities: ["images", "timer"], connectTimeout: 2)
    }

    func makeHost(_ configuration: RoomConfiguration) -> (RoomHost, Recorder<RoomHostEvent>)
    {
        let host = RoomHost(configuration: configuration, playerName: "Host", roomName: "Host · Quiz",
                            roomAttributes: ["rounds": "10"], advertisedAttributes: ["s": "quiz"],
                            transport: self.transport, callbackQueue: nil, addressProvider: { "127.0.0.1" })
        let recorder = Recorder<RoomHostEvent>()
        recorder.observation = host.observe { recorder.add($0) }
        return (host, recorder)
    }

    func makeGuest(_ configuration: RoomConfiguration, name: String) -> (RoomGuest, Recorder<RoomGuestEvent>)
    {
        let guest = RoomGuest(configuration: configuration, playerName: name, playerAttributes: ["avatar": name.lowercased()],
                              transport: self.transport, callbackQueue: nil, retryInterval: 0.05)
        let recorder = Recorder<RoomGuestEvent>()
        recorder.observation = guest.observe { recorder.add($0) }
        return (guest, recorder)
    }

    func waitUntil(_ timeout: TimeInterval = 3, file: StaticString = #file, line: UInt = #line, _ condition: () -> Bool)
    {
        let deadline = Date().addingTimeInterval(timeout)
        while !condition()
        {
            if Date() > deadline
            {
                XCTFail("timed out", file: file, line: line)
                return
            }
            Thread.sleep(forTimeInterval: 0.01)
        }
    }

    func openedInvite(_ host: RoomHost, _ recorder: Recorder<RoomHostEvent>) -> RoomInvite
    {
        host.open()
        var invite: RoomInvite?
        self.waitUntil {
            for event in recorder.events { if case .opened(let found) = event { invite = found } }
            return invite != nil
        }
        return invite!
    }

    func ended(_ recorder: Recorder<RoomGuestEvent>) -> RoomEndReason?
    {
        for event in recorder.events { if case .ended(let reason) = event { return reason } }
        return nil
    }

    func messages(_ recorder: Recorder<RoomGuestEvent>) -> [RoomMessage]
    {
        return recorder.events.compactMap { if case .message(let message) = $0 { return message } else { return nil } }
    }

    // MARK: -

    func testGuestJoinsWithInviteAndMessagesFlowBothWays() throws
    {
        let configuration = self.configuration()
        let (host, hostEvents) = self.makeHost(configuration)
        let invite = self.openedInvite(host, hostEvents)
        XCTAssertEqual(invite.host, "127.0.0.1")
        XCTAssertEqual(invite.fields, ["s": "quiz"])
        XCTAssertEqual(invite.key, host.key)
        XCTAssertEqual(invite.name, "Host")

        let (guest, guestEvents) = self.makeGuest(configuration, name: "Ana")
        guest.join(invite)
        self.waitUntil { guest.status == .joined }
        XCTAssertEqual(guest.seat, 1)
        XCTAssertEqual(guest.roster?.players.map { $0.name }, ["Host", "Ana"])
        XCTAssertEqual(guest.roster?.attributes, ["rounds": "10"])
        XCTAssertEqual(guest.roster?.name, "Host · Quiz")
        XCTAssertEqual(guest.hostAddress, "127.0.0.1")
        XCTAssertEqual(guest.capabilities, ["images", "timer"])
        XCTAssertEqual(host.roster.player(seat: 1)?.attributes, ["avatar": "ana"])

        guest.send(try RoomMessage(tag: "trivia.answer", value: ["choice": 2]))
        self.waitUntil { hostEvents.events.contains { if case .message(let m) = $0 { return m.tag == "trivia.answer" && m.seat == 1 } else { return false } } }

        let big = Data(repeating: 0x5A, count: 200_000)
        host.broadcast(RoomMessage(tag: "puzzle.image", body: big))
        host.send(RoomMessage(tag: "relay", body: Data([1]), seat: 1), to: 1)
        self.waitUntil { self.messages(guestEvents).count == 2 }
        XCTAssertEqual(self.messages(guestEvents)[0].body, big)
        XCTAssertEqual(self.messages(guestEvents)[1].seat, 1)
    }

    func testEightPlayersFitAndTheNinthIsTurnedAway()
    {
        let configuration = self.configuration(max: 8)
        let (host, hostEvents) = self.makeHost(configuration)
        let invite = self.openedInvite(host, hostEvents)
        var guests: [(RoomGuest, Recorder<RoomGuestEvent>)] = []
        for index in 1...7
        {
            let pair = self.makeGuest(configuration, name: "P\(index)")
            pair.0.join(invite)
            guests.append(pair)
        }
        self.waitUntil { guests.allSatisfy { $0.0.status == .joined } }
        XCTAssertEqual(Set(guests.compactMap { $0.0.seat }), Set(1...7))
        self.waitUntil { guests.allSatisfy { $0.0.roster?.players.count == 8 } }

        let (late, lateEvents) = self.makeGuest(configuration, name: "P8")
        late.join(invite)
        self.waitUntil { self.ended(lateEvents) != nil }
        XCTAssertEqual(self.ended(lateEvents), .rejected(RoomRejection(.full)))
    }

    func testWrongKeyIsAStaleInviteAndInviteOnlyNeedsTheKey()
    {
        let open = self.configuration()
        let (host, hostEvents) = self.makeHost(open)
        var invite = self.openedInvite(host, hostEvents)
        invite.key = "0000000000000000"
        let (guest, events) = self.makeGuest(open, name: "Old")
        guest.join(invite)
        self.waitUntil { self.ended(events) != nil }
        XCTAssertEqual(self.ended(events), .rejected(RoomRejection(.staleInvite)))

        // An open room seats a guest from the nearby list (no key).
        let (nearby, _) = self.makeGuest(open, name: "Near")
        nearby.join(endpoint: invite.endpoint, label: "Host")
        self.waitUntil { nearby.status == .joined }

        let closed = self.configuration(access: .inviteOnly)
        let (privateHost, privateEvents) = self.makeHost(closed)
        let privateInvite = self.openedInvite(privateHost, privateEvents)
        let (stranger, strangerEvents) = self.makeGuest(closed, name: "Stranger")
        stranger.join(endpoint: privateInvite.endpoint, label: "Host")
        self.waitUntil { self.ended(strangerEvents) != nil }
        XCTAssertEqual(self.ended(strangerEvents), .rejected(RoomRejection(.inviteRequired)))
        let (friend, _) = self.makeGuest(closed, name: "Friend")
        friend.join(privateInvite)
        self.waitUntil { friend.status == .joined }
    }

    func testOtherGamesAndAdmissionChecksAreRefused()
    {
        let configuration = self.configuration()
        let (host, hostEvents) = self.makeHost(configuration)
        host.admission = { request in request.attributes["avatar"] == "bad" ? RoomRejection(.custom, message: "No.") : nil }
        let invite = self.openedInvite(host, hostEvents)

        let (other, otherEvents) = self.makeGuest(self.configuration(app: "test.puzzle"), name: "Jig")
        other.join(invite)
        self.waitUntil { self.ended(otherEvents) != nil }
        XCTAssertEqual(self.ended(otherEvents), .rejected(RoomRejection(.otherGame)))

        let (bad, badEvents) = self.makeGuest(configuration, name: "Bad")
        bad.join(invite)
        self.waitUntil { self.ended(badEvents) != nil }
        XCTAssertEqual(self.ended(badEvents), .rejected(RoomRejection(.custom, message: "No.")))
    }

    func testStartedRoomsOnlyTakeReturningPlayers()
    {
        let configuration = self.configuration()
        let (host, hostEvents) = self.makeHost(configuration)
        let invite = self.openedInvite(host, hostEvents)
        let (guest, guestEvents) = self.makeGuest(configuration, name: "Ana")
        guest.join(invite)
        self.waitUntil { guest.status == .joined }
        host.setPhase(.playing)
        self.waitUntil { guest.roster?.phase == .playing }
        XCTAssertTrue(guestEvents.events.contains { if case .rosterChanged(let r) = $0 { return r.phase == .playing } else { return false } })

        let (late, lateEvents) = self.makeGuest(configuration, name: "Late")
        late.join(invite)
        self.waitUntil { self.ended(lateEvents) != nil }
        XCTAssertEqual(self.ended(lateEvents), .rejected(RoomRejection(.started)))
    }

    func testDroppedGuestGetsItsSeatBack()
    {
        let configuration = self.configuration()
        let (host, hostEvents) = self.makeHost(configuration)
        let invite = self.openedInvite(host, hostEvents)
        let (guest, guestEvents) = self.makeGuest(configuration, name: "Ana")
        guest.join(invite)
        let (other, _) = self.makeGuest(configuration, name: "Bo")
        other.join(invite)
        self.waitUntil { guest.status == .joined && other.status == .joined }
        let seat = guest.seat
        host.setPhase(.playing)
        self.waitUntil { guest.roster?.phase == .playing }

        self.transport.dropLinks(port: invite.port)
        self.waitUntil { hostEvents.events.contains { if case .playerInterrupted(let p) = $0 { return p.name == "Ana" } else { return false } } }
        XCTAssertTrue(guestEvents.events.contains { if case .interrupted = $0 { return true } else { return false } })
        self.waitUntil { guest.status == .joined && other.status == .joined }
        XCTAssertEqual(guest.seat, seat)
        XCTAssertTrue(guestEvents.events.contains { if case .reconnected = $0 { return true } else { return false } })
        XCTAssertTrue(hostEvents.events.contains { if case .playerReconnected(let p) = $0 { return p.seat == seat } else { return false } })
        self.waitUntil { host.roster.players.allSatisfy { $0.isConnected } }
        XCTAssertEqual(host.roster.players.count, 3)
    }

    func testSeatIsGivenUpAfterTheRejoinWindow()
    {
        let configuration = self.configuration(window: 0.3)
        let (host, hostEvents) = self.makeHost(configuration)
        let invite = self.openedInvite(host, hostEvents)
        let (guest, guestEvents) = self.makeGuest(configuration, name: "Ana")
        guest.join(invite)
        self.waitUntil { guest.status == .joined }

        // The host stops answering: the room is gone for good.
        self.transport.suspendListener(port: invite.port)
        self.transport.dropLinks(port: invite.port)
        self.waitUntil { self.ended(guestEvents) != nil }
        XCTAssertEqual(self.ended(guestEvents), .lost)
        self.waitUntil { hostEvents.events.contains { if case .playerLeft(_, .lost) = $0 { return true } else { return false } } }
        XCTAssertEqual(host.roster.players.count, 1)
    }

    func testKickLeaveAndClose()
    {
        let configuration = self.configuration()
        let (host, hostEvents) = self.makeHost(configuration)
        let invite = self.openedInvite(host, hostEvents)
        let (a, aEvents) = self.makeGuest(configuration, name: "A")
        let (b, bEvents) = self.makeGuest(configuration, name: "B")
        let (c, cEvents) = self.makeGuest(configuration, name: "C")
        for guest in [a, b, c] { guest.join(invite) }
        self.waitUntil { [a, b, c].allSatisfy { $0.status == .joined } }

        host.kick(seat: a.seat!)
        self.waitUntil { self.ended(aEvents) != nil }
        XCTAssertEqual(self.ended(aEvents), .kicked)

        b.leave()
        self.waitUntil { hostEvents.events.contains { if case .playerLeft(let p, .left) = $0 { return p.name == "B" } else { return false } } }
        XCTAssertEqual(self.ended(bEvents), .left)
        self.waitUntil { c.roster?.players.map { $0.name } == ["Host", "C"] }

        host.close()
        self.waitUntil { self.ended(cEvents) != nil }
        XCTAssertEqual(self.ended(cEvents), .closed)
        XCTAssertFalse(host.isOpen)
    }

    func testSuspendedRoomReopensOnItsPortAndGuestsReturn()
    {
        let configuration = self.configuration()
        let (host, hostEvents) = self.makeHost(configuration)
        let invite = self.openedInvite(host, hostEvents)
        let (guest, _) = self.makeGuest(configuration, name: "Ana")
        guest.join(invite)
        self.waitUntil { guest.status == .joined }

        self.transport.suspendListener(port: invite.port)
        self.transport.dropLinks(port: invite.port)
        self.waitUntil { hostEvents.events.contains { if case .suspended = $0 { return true } else { return false } } }
        self.waitUntil { guest.status == .reconnecting }
        host.resume()
        self.waitUntil { guest.status == .joined }
        XCTAssertEqual(guest.seat, 1)
        XCTAssertEqual(host.invite?.port, invite.port)
        XCTAssertTrue(host.isOpen)
    }

    func testUnreachableRoom()
    {
        let (guest, events) = self.makeGuest(self.configuration(), name: "Ana")
        guest.join(endpoint: .address(host: "127.0.0.1", port: 1), label: "Nobody")
        self.waitUntil { self.ended(events) != nil }
        XCTAssertEqual(self.ended(events), .unreachable)
        if case .connecting(let label)? = events.events.first { XCTAssertEqual(label, "Nobody") } else { XCTFail("no connecting event") }
    }
}
