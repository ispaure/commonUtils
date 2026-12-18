import XCTest
@testable import CommonRooms

final class SeatingTests: XCTestCase
{
    func seating(max: Int = 8) -> RoomSeating
    {
        return RoomSeating(host: RoomPlayer(seat: 5, name: "Host"), maxPlayers: max)
    }

    func testHostIsSeatZeroAndGuestsTakeTheLowestFreeSeat()
    {
        var seating = self.seating()
        XCTAssertEqual(seating.players.map { $0.seat }, [0])
        let a = try! seating.admit(name: "A").get()
        let b = try! seating.admit(name: "B").get()
        XCTAssertEqual([a.player.seat, b.player.seat], [1, 2])
        seating.remove(seat: 1)
        XCTAssertEqual(try! seating.admit(name: "C").get().player.seat, 1)
        XCTAssertNil(seating.remove(seat: 0))
    }

    func testRoomFillsAtMaxPlayersIncludingTheHost()
    {
        var seating = self.seating(max: 8)
        for index in 1...7 { XCTAssertEqual(try! seating.admit(name: "P\(index)").get().player.seat, index) }
        XCTAssertTrue(seating.isFull)
        XCTAssertEqual(seating.admit(name: "P8"), .failure(RoomRejection(.full)))
    }

    func testResumeTokenGivesBackTheSeatEvenWhenFullOrStarted()
    {
        var seating = self.seating(max: 2)
        let first = try! seating.admit(name: "A").get()
        let now = Date()
        seating.interrupt(seat: 1, until: now.addingTimeInterval(60))
        XCTAssertEqual(seating.player(seat: 1)?.isConnected, false)
        XCTAssertEqual(seating.admit(name: "B", allowsNewPlayers: true), .failure(RoomRejection(.full)))
        let back = try! seating.admit(name: "A2", resume: first.token, allowsNewPlayers: false).get()
        guard case .resumed(let player, let token) = back else { return XCTFail("not resumed") }
        XCTAssertEqual(player.seat, 1)
        XCTAssertEqual(player.name, "A2")
        XCTAssertTrue(player.isConnected)
        XCTAssertEqual(token, first.token)
        XCTAssertNil(seating.heldUntil(seat: 1))
    }

    func testNewPlayersAreRefusedOnceStarted()
    {
        var seating = self.seating()
        XCTAssertEqual(seating.admit(name: "Late", resume: "unknown", allowsNewPlayers: false), .failure(RoomRejection(.started)))
    }

    func testHeldSeatsExpire()
    {
        var seating = self.seating()
        let a = try! seating.admit(name: "A").get()
        _ = try! seating.admit(name: "B").get()
        let now = Date()
        seating.interrupt(seat: 1, until: now.addingTimeInterval(10))
        XCTAssertEqual(seating.expire(now: now), [])
        XCTAssertEqual(seating.expire(now: now.addingTimeInterval(11)).map { $0.name }, ["A"])
        XCTAssertEqual(seating.players.map { $0.seat }, [0, 2])
        XCTAssertNil(seating.seat(resumeToken: a.token))
        XCTAssertEqual(seating.admit(name: "A", resume: a.token).map { $0.player.seat }, .success(1))
    }
}
