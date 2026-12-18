import XCTest
@testable import CommonRoomsUI
import CommonRooms

final class LobbyControllerTests: XCTestCase
{
    func configuration() -> RoomConfiguration
    {
        return RoomConfiguration(serviceType: "_test._tcp", urlScheme: "test", appID: "test.lobby", maxPlayers: 4, connectTimeout: 2)
    }

    func spin(until condition: () -> Bool, timeout: TimeInterval = 3, file: StaticString = #file, line: UInt = #line)
    {
        let deadline = Date().addingTimeInterval(timeout)
        while !condition()
        {
            if Date() > deadline { return XCTFail("timed out", file: file, line: line) }
            RunLoop.current.run(until: Date().addingTimeInterval(0.01))
        }
    }

    func lobby(_ transport: RoomTransport, name: String) -> RoomLobbyController
    {
        let lobby = RoomLobbyController(configuration: self.configuration(), nameDefaultsKey: nil, defaultName: name)
        lobby.transport = transport
        lobby.addressProvider = { "127.0.0.1" }
        return lobby
    }

    func testHostAndGuestLobbiesFollowEachOther()
    {
        let transport = RoomLoopbackTransport()
        let host = self.lobby(transport, name: "Marc")
        var started = false
        host.onStart = { started = true }
        var createdHost: RoomHost?
        host.onHostCreated = { createdHost = $0 }
        host.hostRoom()
        XCTAssertEqual(host.state, .opening)
        XCTAssertNotNil(createdHost)
        self.spin(until: { host.state == .hosting })
        XCTAssertEqual(host.invite?.host, "127.0.0.1")
        XCTAssertFalse(host.canStart)

        let guest = self.lobby(transport, name: "  ")
        var changes = 0
        let observation = guest.observe { changes += 1 }
        guest.join(host.invite!)
        self.spin(until: { guest.state == .joined })
        XCTAssertGreaterThan(changes, 0)
        XCTAssertEqual(guest.seat, 1)
        XCTAssertEqual(guest.players.map { $0.name }, ["Marc", "Name"])
        self.spin(until: { host.canStart })

        host.startGame()
        XCTAssertTrue(started)
        self.spin(until: { guest.roster?.phase == .playing })

        host.leave()
        self.spin(until: { guest.state == .idle })
        XCTAssertEqual(guest.notice, RoomStrings.english.roomClosed)
        XCTAssertNil(guest.roster)
        observation.cancel()
    }

    func testJoinTextNeedsAnInvite()
    {
        let lobby = self.lobby(RoomLoopbackTransport(), name: "A")
        XCTAssertFalse(lobby.join(text: "hello"))
        XCTAssertEqual(lobby.state, .idle)
        XCTAssertTrue(lobby.isInvite("test://join/10.0.0.1:5000?v=1"))
        XCTAssertFalse(lobby.isInvite("other://join/10.0.0.1:5000?v=1"))
    }

    func testUnreachableRoomLeavesANotice()
    {
        let lobby = self.lobby(RoomLoopbackTransport(), name: "A")
        XCTAssertTrue(lobby.join(text: "127.0.0.1:9"))
        XCTAssertEqual(lobby.state, .connecting("127.0.0.1:9"))
        self.spin(until: { lobby.state == .idle })
        XCTAssertEqual(lobby.notice, RoomStrings.english.unreachable)
    }
}
