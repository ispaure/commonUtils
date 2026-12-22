import XCTest
import Vision
@testable import CommonRooms

final class InviteTests: XCTestCase
{
    func testRoundTripWithAppFields()
    {
        let invite = RoomInvite(scheme: "sarahmon", host: "172.20.10.1", port: 52144, name: "Sarah & Léa", key: "0a1b2c3d4e5f6a7b",
                                fields: ["s": "gba"])
        let url = invite.url
        XCTAssertTrue(url.absoluteString.hasPrefix("sarahmon://join/172.20.10.1:52144?v=1&n="), url.absoluteString)
        XCTAssertEqual(RoomInvite(url: url, scheme: "sarahmon"), invite)
        XCTAssertEqual(RoomInvite(url: url, scheme: "SARAHMON"), invite)
        XCTAssertNil(RoomInvite(url: url, scheme: "bobmorane"))
    }

    func testOlderInvitesWithoutVersionStillRead()
    {
        let url = URL(string: "sarahmon://join/192.168.1.4:4242?s=ds&n=Sarah&k=abc")!
        let invite = RoomInvite(url: url, scheme: "sarahmon")
        XCTAssertEqual(invite?.version, 1)
        XCTAssertEqual(invite?.name, "Sarah")
        XCTAssertEqual(invite?.key, "abc")
        XCTAssertEqual(invite?.fields, ["s": "ds"])
    }

    func testTextFindsTheLinkInAMessageOrABareAddress()
    {
        let message = "Join me! <bobmorane://join/10.0.0.7:5000?v=1&n=Marc&k=ff> see you"
        XCTAssertEqual(RoomInvite(text: message, scheme: "bobmorane")?.host, "10.0.0.7")
        let typed = RoomInvite(text: "  192.168.1.4:4242 ", scheme: "bobmorane")
        XCTAssertEqual(typed?.port, 4242)
        XCTAssertEqual(typed?.key, "")
        XCTAssertEqual(typed?.label, "192.168.1.4:4242")
        XCTAssertNil(RoomInvite(text: "192.168.1.4:4242 and 192.168.1.5:4242", scheme: "bobmorane"))
        XCTAssertNil(RoomInvite(text: "nothing here", scheme: "bobmorane"))
    }

    func testOnlyDottedIPv4AndRealPorts()
    {
        XCTAssertNil(RoomInvite.hostAndPort("192.168.1:80"))
        XCTAssertNil(RoomInvite.hostAndPort("192.168.1.256:80"))
        XCTAssertNil(RoomInvite.hostAndPort("192.168.1.4:0"))
        XCTAssertNil(RoomInvite.hostAndPort("192.168..4:80"))
        XCTAssertNil(RoomInvite.hostAndPort("192.168.1.4:70000"))
        XCTAssertEqual(RoomInvite.hostAndPort("10.0.0.1:1")?.port, 1)
    }

    func testReservedFieldsCannotBeOverwrittenByAppFields()
    {
        let invite = RoomInvite(scheme: "x", host: "10.0.0.1", port: 9, name: "A", key: "k", fields: ["k": "evil", "z": "1"])
        let read = RoomInvite(url: invite.url, scheme: "x")
        XCTAssertEqual(read?.key, "k")
        XCTAssertEqual(read?.fields, ["z": "1"])
    }

    func testLocalAddressPrefersHotspotThenWiFiThenPrivate()
    {
        typealias I = RoomLocalAddress.Interface
        XCTAssertEqual(RoomLocalAddress.preferred(among: [I(name: "en0", address: "192.168.1.4"), I(name: "bridge100", address: "172.20.10.1")]), "172.20.10.1")
        XCTAssertEqual(RoomLocalAddress.preferred(among: [I(name: "en2", address: "10.0.0.2"), I(name: "en0", address: "192.168.1.4")]), "192.168.1.4")
        XCTAssertEqual(RoomLocalAddress.preferred(among: [I(name: "en0", address: "130.15.1.1"), I(name: "en1", address: "10.1.1.1")]), "10.1.1.1")
        XCTAssertEqual(RoomLocalAddress.preferred(among: [I(name: "en0", address: "130.15.1.1")]), "130.15.1.1")
        XCTAssertNil(RoomLocalAddress.preferred(among: [I(name: "pdp_ip0", address: "10.20.30.40")]))
        XCTAssertFalse(RoomLocalAddress.isLocal("172.32.0.1"))
        XCTAssertTrue(RoomLocalAddress.isLocal("169.254.3.3"))
    }

    func testServiceNamesFitOneDNSLabel()
    {
        let long = String(repeating: "é", count: 40) + " · Pokémon"
        let name = RoomServiceName.make(long)
        XCTAssertLessThanOrEqual(name.utf8.count, 63)
        XCTAssertEqual(name, String(repeating: "é", count: 31))
        XCTAssertEqual(RoomServiceName.make("Sarah · "), "Sarah")
        XCTAssertEqual(RoomServiceName.make(""), "Room")
    }

    func testQRCodeRenders()
    {
        let invite = RoomInvite(scheme: "bobmorane", host: "10.0.0.7", port: 5000, name: "Marc", key: "0011223344556677")
        let image = RoomQRCode.cgImage(for: invite.url.absoluteString, scale: 4)
        XCTAssertNotNil(image)
        XCTAssertEqual(image.map { $0.width % 4 }, 0)
    }

    func testStyledQRPreservesTheInvite() throws
    {
        let invite = RoomInvite(scheme: "sarahmon", host: "172.20.10.1", port: 52144,
                                name: "Sarah & Léa", key: "0a1b2c3d4e5f6a7b", fields: ["s": "gba"])
        let text = invite.scanURL.absoluteString
        XCTAssertLessThan(text.utf8.count, invite.url.absoluteString.utf8.count)
        let parsed = try XCTUnwrap(RoomInvite(url: invite.scanURL, scheme: invite.scheme))
        XCTAssertEqual(parsed.endpoint, invite.endpoint)
        XCTAssertEqual(parsed.key, invite.key)
        XCTAssertEqual(parsed.fields, invite.fields)
        XCTAssertEqual(parsed.version, invite.version)
        let badge = RoomQRBadge(rows: [" ## ", "####", "#++#", " ## "], paper: 0x333A6E,
                                ink: 0xFDF1F7, accent: 0xF0BC47)
        let style = RoomQRCodeStyle(ink: 0x333A6E, finder: 0x8A365B, paper: 0xFDF1F7,
                                    cornerInks: [0x8A365B, 0x333A6E, 0x2F5543], badge: badge,
                                    inkAt: { x, y in x + y < 1 ? 0x333A6E : 0x8A365B })
        let image = try XCTUnwrap(RoomQRCode.cgImage(for: text, style: style))
        let native = try XCTUnwrap(RoomQRCode.cgImage(for: text, scale: 1, correctionLevel: "Q"))
        // Core Image has one blank module and the styled bitmap has four.
        XCTAssertEqual(image.width, (native.width + 6) * 12)
        XCTAssertEqual(image.height, image.width)
        let request = VNDetectBarcodesRequest()
        request.symbologies = [.qr]
        try VNImageRequestHandler(cgImage: image).perform([request])
        XCTAssertEqual(request.results?.first?.payloadStringValue, text)
    }
}
