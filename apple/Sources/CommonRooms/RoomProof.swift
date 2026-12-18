//
//  RoomProof.swift
//  CommonRooms
//
//  An invite carries the room's key; a guest proves it has the key without sending it:
//  proof = lowercase hex of HMAC-SHA256(key: UTF-8 key, message: UTF-8 "<app>|<nonce>"),
//  where the nonce comes from the host's challenge on this connection.
//
//  Legacy-safe: CommonCrypto (iOS 12), not CryptoKit.
//

import Foundation
import CommonCrypto

public enum RoomProof
{
    /// The proof a guest sends for `key`, for this app and this challenge.
    public static func make(key: String, appID: String, nonce: String) -> String
    {
        return self.hex(self.hmacSHA256(key: Data(key.utf8), message: Data("\(appID)|\(nonce)".utf8)))
    }

    /// Whether `proof` is the right one, compared in constant time.
    public static func verify(_ proof: String, key: String, appID: String, nonce: String) -> Bool
    {
        let expected = Array(self.make(key: key, appID: appID, nonce: nonce).utf8)
        let given = Array(proof.lowercased().utf8)
        guard expected.count == given.count else { return false }
        var difference: UInt8 = 0
        for index in 0..<expected.count
        {
            difference |= expected[index] ^ given[index]
        }
        return difference == 0
    }

    /// HMAC-SHA256 of `message` with `key`.
    public static func hmacSHA256(key: Data, message: Data) -> Data
    {
        var digest = [UInt8](repeating: 0, count: Int(CC_SHA256_DIGEST_LENGTH))
        key.withUnsafeBytes { (keyBytes: UnsafeRawBufferPointer) in
            message.withUnsafeBytes { (messageBytes: UnsafeRawBufferPointer) in
                CCHmac(CCHmacAlgorithm(kCCHmacAlgSHA256), keyBytes.baseAddress, key.count,
                       messageBytes.baseAddress, message.count, &digest)
            }
        }
        return Data(digest)
    }

    /// `byteCount` random bytes as lowercase hex (keys, nonces, resume tokens).
    public static func randomHex(byteCount: Int) -> String
    {
        var generator = SystemRandomNumberGenerator()
        var bytes = [UInt8](repeating: 0, count: byteCount)
        for index in 0..<byteCount
        {
            bytes[index] = UInt8.random(in: 0...255, using: &generator)
        }
        return self.hex(Data(bytes))
    }

    static func hex(_ data: Data) -> String
    {
        let digits = Array("0123456789abcdef")
        var text = ""
        text.reserveCapacity(data.count * 2)
        for byte in data
        {
            text.append(digits[Int(byte >> 4)])
            text.append(digits[Int(byte & 0x0F)])
        }
        return text
    }
}
