//
//  RoomWire.swift
//  CommonRooms
//
//  The bytes on the wire, shared by every app and by both the modern and the iOS 12
//  builds, so an old iPad and a new iPhone play in the same room.
//
//  One TCP connection carries frames:
//      UInt32 big-endian length | envelope            (length counts the envelope)
//  and each envelope is:
//      UInt8 kind | UInt8 seat | UInt16 big-endian tag length | tag (UTF-8) | body
//  kind 0 is the room's own control traffic (JSON bodies), kind 1 an app message whose
//  body the app defines. docs/development/reference/apple/rooms.md is the specification.
//
//  Legacy-safe: Foundation only.
//

import Foundation

/// Versions and limits of the CommonRooms protocol.
public enum RoomProtocol
{
    /// The protocol this build speaks. Raise it when the control messages change.
    public static let version = 1
    /// The oldest protocol this build still accepts from the other side.
    public static let minimumVersion = 1
    /// The largest frame a room accepts unless its configuration says otherwise (16 MiB,
    /// room for a puzzle picture). A bigger frame closes the connection.
    public static let defaultMaximumMessageSize = 16 * 1024 * 1024
    /// The size of the frame header (the big-endian length).
    public static let frameHeaderSize = 4
}

/// A message an app sends through a room. The tag names its type ("trivia.round",
/// "jigsaw.move"); the body is the app's own bytes, usually JSON from `init(tag:value:)`.
public struct RoomMessage: Equatable
{
    /// The app's name for this kind of message. Tags starting with "room." are reserved.
    public var tag: String
    /// The app's payload.
    public var body: Data
    /// Who the message is from: 0 is the host. On the host, the seat of the guest that sent
    /// it (the room fills it in). On a guest, the seat the host says it is from, which lets a
    /// host relay one guest's move to the others.
    public var seat: Int

    public init(tag: String, body: Data = Data(), seat: Int = 0)
    {
        self.tag = tag
        self.body = body
        self.seat = seat
    }

    /// A message whose body is `value` as JSON.
    public init<Value: Encodable>(tag: String, value: Value, seat: Int = 0) throws
    {
        self.init(tag: tag, body: try RoomJSON.encode(value), seat: seat)
    }

    /// The body read back as JSON.
    public func decode<Value: Decodable>(_ type: Value.Type) throws -> Value
    {
        return try RoomJSON.decode(type, from: self.body)
    }
}

/// The JSON coding every room message uses: sorted keys, ISO dates, no escaping tricks,
/// so other platforms read the same bytes.
public enum RoomJSON
{
    public static func encode<Value: Encodable>(_ value: Value) throws -> Data
    {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        encoder.dateEncodingStrategy = .iso8601
        return try encoder.encode(value)
    }

    public static func decode<Value: Decodable>(_ type: Value.Type, from data: Data) throws -> Value
    {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        return try decoder.decode(type, from: data)
    }
}

/// One frame's content: what the message is (control or app), who it is from, its tag and
/// its body.
public struct RoomEnvelope: Equatable
{
    public enum Kind: UInt8
    {
        /// The room's own messages (challenge, hello, welcome, roster…), JSON bodies.
        case control = 0
        /// An app message: `RoomMessage`.
        case app = 1
    }

    public var kind: Kind
    public var seat: Int
    public var tag: String
    public var body: Data

    public init(kind: Kind, seat: Int = 0, tag: String, body: Data = Data())
    {
        self.kind = kind
        self.seat = seat
        self.tag = tag
        self.body = body
    }

    /// The envelope's bytes (without the frame's length header).
    public func encoded() -> Data
    {
        let tagBytes = Array(self.tag.utf8.prefix(Int(UInt16.max)))
        var data = Data(capacity: 4 + tagBytes.count + self.body.count)
        let seat = UInt8(clamping: self.seat)
        let tagLength = UInt16(tagBytes.count)
        data.append(self.kind.rawValue)
        data.append(seat)
        data.append(UInt8(tagLength >> 8))
        data.append(UInt8(tagLength & 0xFF))
        data.append(contentsOf: tagBytes)
        data.append(self.body)
        return data
    }

    /// Reads an envelope. Returns nil for a malformed one, or one of an unknown kind (a
    /// later protocol's), which the receiver skips.
    public init?(decoding data: Data)
    {
        let start = data.startIndex
        guard data.count >= 4, let kind = Kind(rawValue: data[start]) else { return nil }
        let tagLength = (Int(data[start + 2]) << 8) | Int(data[start + 3])
        let tagEnd = start + 4 + tagLength
        guard data.endIndex >= tagEnd, let tag = String(data: data[(start + 4)..<tagEnd], encoding: .utf8) else { return nil }
        self.kind = kind
        self.seat = Int(data[start + 1])
        self.tag = tag
        self.body = Data(data[tagEnd..<data.endIndex])
    }
}

/// Frames payloads for the stream and splits a received stream back into payloads.
public enum RoomFraming
{
    /// `payload` with its big-endian length in front.
    public static func frame(_ payload: Data) -> Data
    {
        let length = UInt32(payload.count)
        var frame = Data(capacity: payload.count + RoomProtocol.frameHeaderSize)
        frame.append(UInt8(length >> 24))
        frame.append(UInt8((length >> 16) & 0xFF))
        frame.append(UInt8((length >> 8) & 0xFF))
        frame.append(UInt8(length & 0xFF))
        frame.append(payload)
        return frame
    }
}

/// Collects bytes as they arrive and hands back whole frame payloads.
public struct RoomFrameDecoder
{
    public enum Failure: Error, Equatable
    {
        /// A length of 0 or above the limit: the stream is broken, close the connection.
        case invalidLength(Int)
    }

    public let maximumSize: Int
    private var buffer = Data()

    public init(maximumSize: Int = RoomProtocol.defaultMaximumMessageSize)
    {
        self.maximumSize = maximumSize
    }

    /// The bytes received but not yet part of a whole frame.
    public var pendingByteCount: Int { return self.buffer.count }

    /// Adds received bytes and returns every frame they complete, in order.
    public mutating func append(_ data: Data) throws -> [Data]
    {
        self.buffer.append(data)
        var frames: [Data] = []
        while self.buffer.count >= RoomProtocol.frameHeaderSize
        {
            let start = self.buffer.startIndex
            var length = 0
            for index in 0..<RoomProtocol.frameHeaderSize
            {
                length = (length << 8) | Int(self.buffer[start + index])
            }
            guard length >= 1, length <= self.maximumSize else {
                self.buffer.removeAll()
                throw Failure.invalidLength(length)
            }
            let end = start + RoomProtocol.frameHeaderSize + length
            guard self.buffer.endIndex >= end else { break }
            frames.append(Data(self.buffer[(start + RoomProtocol.frameHeaderSize)..<end]))
            self.buffer.removeSubrange(start..<end)
        }
        if self.buffer.isEmpty
        {
            // Drop the storage of a large frame once it is consumed.
            self.buffer = Data()
        }
        return frames
    }

    public mutating func reset()
    {
        self.buffer = Data()
    }
}
