import XCTest
@testable import CommonRooms

final class ProofTests: XCTestCase
{
    func testHMACMatchesRFC4231()
    {
        let digest = RoomProof.hmacSHA256(key: Data("Jefe".utf8), message: Data("what do ya want for nothing?".utf8))
        XCTAssertEqual(RoomProof.hex(digest), "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843")
    }

    func testProofIsBoundToKeyAppAndNonce()
    {
        let proof = RoomProof.make(key: "k1", appID: "bobmorane.trivia", nonce: "n1")
        XCTAssertEqual(proof.count, 64)
        XCTAssertEqual(proof, RoomProof.hex(RoomProof.hmacSHA256(key: Data("k1".utf8), message: Data("bobmorane.trivia|n1".utf8))))
        XCTAssertTrue(RoomProof.verify(proof, key: "k1", appID: "bobmorane.trivia", nonce: "n1"))
        XCTAssertTrue(RoomProof.verify(proof.uppercased(), key: "k1", appID: "bobmorane.trivia", nonce: "n1"))
        XCTAssertFalse(RoomProof.verify(proof, key: "k2", appID: "bobmorane.trivia", nonce: "n1"))
        XCTAssertFalse(RoomProof.verify(proof, key: "k1", appID: "jane.jigsaw", nonce: "n1"))
        XCTAssertFalse(RoomProof.verify(proof, key: "k1", appID: "bobmorane.trivia", nonce: "n2"))
        XCTAssertFalse(RoomProof.verify("", key: "k1", appID: "bobmorane.trivia", nonce: "n1"))
    }

    func testRandomHex()
    {
        let a = RoomProof.randomHex(byteCount: 16)
        XCTAssertEqual(a.count, 32)
        XCTAssertTrue(a.allSatisfy { "0123456789abcdef".contains($0) })
        XCTAssertNotEqual(a, RoomProof.randomHex(byteCount: 16))
    }
}
