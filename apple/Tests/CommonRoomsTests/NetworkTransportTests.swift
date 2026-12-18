import XCTest
@testable import CommonRooms

/// The real TCP transport over loopback. Opt in with COMMONROOMS_NETWORK_TESTS=1: it opens a
/// listening socket and advertises a Bonjour service, which a firewall or sandbox may refuse.
final class NetworkTransportTests: XCTestCase
{
    func testHostAndGuestOverTCP() throws
    {
        guard ProcessInfo.processInfo.environment["COMMONROOMS_NETWORK_TESTS"] == "1" else {
            throw XCTSkip("Set COMMONROOMS_NETWORK_TESTS=1 to run the TCP loopback test.")
        }
        let configuration = RoomConfiguration(serviceType: "_commonrooms-test._tcp", urlScheme: "test", appID: "test.network",
                                              includesPeerToPeer: false, connectTimeout: 5)
        let host = RoomHost(configuration: configuration, playerName: "Host", callbackQueue: nil, addressProvider: { "127.0.0.1" })
        let hostEvents = Recorder<RoomHostEvent>()
        hostEvents.observation = host.observe { hostEvents.add($0) }
        host.open()
        let deadline = Date().addingTimeInterval(5)
        while host.invite == nil && Date() < deadline { Thread.sleep(forTimeInterval: 0.02) }
        let invite = try XCTUnwrap(host.invite)

        let guest = RoomGuest(configuration: configuration, playerName: "Guest", callbackQueue: nil)
        let guestEvents = Recorder<RoomGuestEvent>()
        guestEvents.observation = guest.observe { guestEvents.add($0) }
        guest.join(invite)
        while guest.status != .joined && Date() < deadline.addingTimeInterval(5) { Thread.sleep(forTimeInterval: 0.02) }
        XCTAssertEqual(guest.status, .joined)

        let picture = Data((0..<1_500_000).map { UInt8(truncatingIfNeeded: $0) })
        host.broadcast(RoomMessage(tag: "jigsaw.image", body: picture))
        guest.send(RoomMessage(tag: "ping", body: Data([1])))
        let end = Date().addingTimeInterval(10)
        func received() -> Data? {
            for event in guestEvents.events { if case .message(let m) = event, m.tag == "jigsaw.image" { return m.body } }
            return nil
        }
        while received() == nil && Date() < end { Thread.sleep(forTimeInterval: 0.02) }
        XCTAssertEqual(received(), picture)
        XCTAssertTrue(hostEvents.events.contains { if case .message(let m) = $0 { return m.tag == "ping" } else { return false } })

        host.close()
        while guest.status == .joined && Date() < end { Thread.sleep(forTimeInterval: 0.02) }
        XCTAssertEqual(guest.status, .ended(.closed))
    }
}
