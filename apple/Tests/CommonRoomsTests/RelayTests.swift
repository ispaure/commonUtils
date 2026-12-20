import XCTest
@testable import CommonRooms

final class RelayTests: XCTestCase {
    func testCompactInvitationCanOpenFromItsAppOrHTTPSPage() {
        let ticket = RoomRelayTicket()
        let page = URL(string: "https://example.net/jigsaw")!
        let invite = RoomInvite(scheme: "janejigsaw", ticket: ticket)
        XCTAssertEqual(ticket.token.count, 65)
        XCTAssertEqual(RoomInvite(url: invite.scanURL, scheme: "janejigsaw"), invite)
        XCTAssertEqual(RoomInvite(text: "Join: \(ticket.url(scheme: "janejigsaw", webPage: page))",
                                  scheme: "janejigsaw", webPage: page), invite)
        XCTAssertNil(RoomInvite(url: ticket.url(scheme: "anotherapp"), scheme: "janejigsaw"))
        XCTAssertNil(RoomInvite(url: ticket.url(scheme: "janejigsaw", webPage: page), scheme: "janejigsaw",
                               webPage: URL(string: "https://example.net/other")))
    }

    @available(iOS 13.0, macOS 10.15, *)
    func testRelayRecordsAreAuthenticatedInOrderAndAfterReconnect() throws {
        let ticket = RoomRelayTicket()
        let host = Data(repeating: 1, count: 32)
        let guest = Data(repeating: 2, count: 32)
        let photo = Data("Example photo bytes".utf8)
        var sender = RoomRelayRecords(ticket: ticket, app: "jigsaw", hostChallenge: host, guestChallenge: guest, fromHost: true)
        var receiver = sender
        var newConnection = RoomRelayRecords(ticket: ticket, app: "jigsaw", hostChallenge: host,
                                              guestChallenge: Data(repeating: 3, count: 32), fromHost: true)
        var reverse = RoomRelayRecords(ticket: ticket, app: "jigsaw", hostChallenge: host, guestChallenge: guest, fromHost: false)
        let first = try sender.seal(photo)
        let second = try sender.seal(photo)
        XCTAssertThrowsError(try newConnection.open(first))
        XCTAssertThrowsError(try reverse.open(first))
        XCTAssertThrowsError(try receiver.open(second))
        XCTAssertEqual(try receiver.open(first), photo)
        XCTAssertThrowsError(try receiver.open(first))
        XCTAssertEqual(try receiver.open(second), photo)
    }
}
