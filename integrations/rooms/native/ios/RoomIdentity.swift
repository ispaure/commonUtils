import CryptoKit
import Foundation

@objc(CURoomIdentity)
final class CURoomIdentity: NSObject {
    private let key = P256.Signing.PrivateKey()

    @objc func privatePEM() -> Data { Data(key.pemRepresentation.utf8) }
    @objc func publicPoint() -> Data { key.publicKey.x963Representation }

    @objc func signature(_ data: Data) -> Data? {
        try? key.signature(for: data).derRepresentation
    }
}
