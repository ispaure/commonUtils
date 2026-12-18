import XCTest
@testable import CommonRoomsUI
import CommonRooms

final class StandingsTests: XCTestCase
{
    func testRanksShareTiesAndSkip()
    {
        let standings = RoomStandings(scores: [
            RoomScore(seat: 2, name: "C", score: 5),
            RoomScore(seat: 0, name: "A", score: 9),
            RoomScore(seat: 1, name: "B", score: 5),
            RoomScore(seat: 3, name: "D", score: 1),
        ])
        XCTAssertEqual(standings.entries.map { $0.name }, ["A", "B", "C", "D"])
        XCTAssertEqual(standings.entries.map { $0.rank }, [1, 2, 2, 4])
        XCTAssertEqual(standings.winner?.name, "A")
        XCTAssertFalse(standings.isTie)
    }

    func testTiedWinners()
    {
        let standings = RoomStandings(scores: [RoomScore(seat: 1, name: "B", score: 3), RoomScore(seat: 0, name: "A", score: 3)])
        XCTAssertTrue(standings.isTie)
        XCTAssertNil(standings.winner)
        XCTAssertEqual(standings.winners.map { $0.seat }, [0, 1])
    }

    func testLowerIsBetterAndEmpty()
    {
        let standings = RoomStandings(scores: [RoomScore(seat: 0, name: "A", score: 40), RoomScore(seat: 1, name: "B", score: 31)], lowerIsBetter: true)
        XCTAssertEqual(standings.winner?.name, "B")
        XCTAssertNil(RoomStandings(scores: []).winner)
        XCTAssertFalse(RoomStandings(scores: []).isTie)
    }

    func testTiebreakOrdersEqualScores()
    {
        let standings = RoomStandings(scores: [
            RoomScore(seat: 0, name: "A", score: 1800, tiebreak: 9000),
            RoomScore(seat: 1, name: "B", score: 1800, tiebreak: 4200),
            RoomScore(seat: 2, name: "C", score: 1800, tiebreak: 9000),
            RoomScore(seat: 3, name: "D", score: 300),
        ])
        XCTAssertEqual(standings.entries.map { $0.seat }, [1, 0, 2, 3])
        XCTAssertEqual(standings.entries.map { $0.rank }, [1, 2, 2, 4])
        XCTAssertEqual(standings.winner?.name, "B")
        XCTAssertFalse(standings.isTie)
        let untimed = RoomStandings(scores: [RoomScore(seat: 0, name: "A", score: 5), RoomScore(seat: 1, name: "B", score: 5, tiebreak: 1)])
        XCTAssertTrue(untimed.isTie)
    }

    func testScoresTravelAsJSON() throws
    {
        let scores = [RoomScore(seat: 1, name: "Léa", score: 12, detail: "6 right")]
        let message = try RoomMessage(tag: "trivia.final", value: scores)
        XCTAssertEqual(try message.decode([RoomScore].self), scores)
    }

    func testStringsExplainEveryEnding()
    {
        let strings = RoomStrings.english
        XCTAssertNil(strings.message(for: .left))
        for reason: RoomEndReason in [.closed, .kicked, .unreachable, .lost, .broken, .rejected(RoomRejection(.full))]
        {
            XCTAssertFalse((strings.message(for: reason) ?? "").isEmpty)
        }
        XCTAssertEqual(strings.message(for: RoomRejection(.custom, message: "Pas maintenant")), "Pas maintenant")
        XCTAssertEqual(strings.points(1), "1 point")
        XCTAssertEqual(strings.points(3), "3 points")
        var french = RoomStrings.english
        french.points = { "\($0) pt" }
        XCTAssertEqual(french.points(2), "2 pt")
    }

    func testLayoutFollowsWidth()
    {
        XCTAssertFalse(RoomLayout.isSideBySide(width: 390))
        XCTAssertTrue(RoomLayout.isSideBySide(width: 820))
        XCTAssertGreaterThanOrEqual(RoomLayout.qrSide(forWidth: 320, height: 480), 160)
        XCTAssertLessThanOrEqual(RoomLayout.qrSide(forWidth: 1366, height: 1024), 420)
    }
}
