import XCTest
@testable import CommonRooms

final class WireTests: XCTestCase
{
    func testFramesSurviveEverySplit()
    {
        let payloads = [Data([1]), Data("hello".utf8), Data(repeating: 0xAB, count: 300)]
        let stream = payloads.map { RoomFraming.frame($0) }.reduce(Data(), +)
        for split in 1...stream.count
        {
            var decoder = RoomFrameDecoder()
            var received: [Data] = []
            var offset = 0
            while offset < stream.count
            {
                let end = min(stream.count, offset + split)
                received += try! decoder.append(stream.subdata(in: offset..<end))
                offset = end
            }
            XCTAssertEqual(received, payloads, "split \(split)")
            XCTAssertEqual(decoder.pendingByteCount, 0)
        }
    }

    func testFrameHeaderIsBigEndianLength()
    {
        XCTAssertEqual([UInt8](RoomFraming.frame(Data(repeating: 7, count: 258)).prefix(4)), [0, 0, 1, 2])
    }

    func testZeroAndOversizedLengthsBreakTheStream()
    {
        var decoder = RoomFrameDecoder(maximumSize: 10)
        XCTAssertThrowsError(try decoder.append(Data([0, 0, 0, 0]))) { error in
            XCTAssertEqual(error as? RoomFrameDecoder.Failure, .invalidLength(0))
        }
        var small = RoomFrameDecoder(maximumSize: 10)
        XCTAssertThrowsError(try small.append(Data([0, 0, 0, 11]))) { error in
            XCTAssertEqual(error as? RoomFrameDecoder.Failure, .invalidLength(11))
        }
        var exact = RoomFrameDecoder(maximumSize: 10)
        XCTAssertEqual(try exact.append(RoomFraming.frame(Data(repeating: 1, count: 10))).count, 1)
    }

    func testEnvelopeRoundTrip()
    {
        let envelope = RoomEnvelope(kind: .app, seat: 3, tag: "jigsaw.move·é", body: Data([9, 8, 7]))
        let bytes = envelope.encoded()
        XCTAssertEqual([UInt8](bytes.prefix(4)), [1, 3, 0, UInt8("jigsaw.move·é".utf8.count)])
        XCTAssertEqual(RoomEnvelope(decoding: bytes), envelope)
        // A slice that does not start at index 0 decodes too.
        let padded = Data([0xFF]) + bytes
        XCTAssertEqual(RoomEnvelope(decoding: padded[1...]), envelope)
    }

    func testUnknownKindsAndTruncatedEnvelopesAreSkipped()
    {
        XCTAssertNil(RoomEnvelope(decoding: Data([7, 0, 0, 0])))
        XCTAssertNil(RoomEnvelope(decoding: Data([1, 0, 0, 5, 65])))
        XCTAssertNil(RoomEnvelope(decoding: Data([1, 0])))
        XCTAssertEqual(RoomEnvelope(decoding: Data([0, 0, 0, 0]))?.tag, "")
    }

    func testMessagesCarryJSON() throws
    {
        struct Round: Codable, Equatable { var question: String; var choices: [String] }
        let round = Round(question: "Qui est Bob Morane ?", choices: ["Un aventurier", "Un pilote"])
        let message = try RoomMessage(tag: "trivia.round", value: round, seat: 0)
        XCTAssertEqual(try message.decode(Round.self), round)
    }

    func testControlMessagesAreReadableJSON() throws
    {
        let rejection = RoomRejection(.full)
        let text = String(data: try RoomJSON.encode(rejection), encoding: .utf8)
        XCTAssertEqual(text, "{\"code\":\"full\"}")
        let unknown = try RoomJSON.decode(RoomRejection.self, from: Data("{\"code\":\"later\",\"message\":\"x\"}".utf8))
        XCTAssertEqual(unknown, RoomRejection(.custom, message: "x"))
    }
}
