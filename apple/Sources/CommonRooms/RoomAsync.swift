//
//  RoomAsync.swift
//  CommonRooms
//
//  Modern extras: the host's, guest's and browser's events as AsyncStreams, for apps
//  written with async/await. The same events as `observe(_:)`.
//
//  Modern only: compiled out with COMMONUTILS_LEGACY_IOS.
//

#if !COMMONUTILS_LEGACY_IOS
import Foundation

@available(iOS 13.0, macOS 10.15, *)
extension RoomHost
{
    /// Every event from now on, until the stream's consumer stops.
    public var events: AsyncStream<RoomHostEvent> {
        return AsyncStream { continuation in
            let observation = self.observe { continuation.yield($0) }
            continuation.onTermination = { _ in observation.cancel() }
        }
    }
}

@available(iOS 13.0, macOS 10.15, *)
extension RoomGuest
{
    public var events: AsyncStream<RoomGuestEvent> {
        return AsyncStream { continuation in
            let observation = self.observe { continuation.yield($0) }
            continuation.onTermination = { _ in observation.cancel() }
        }
    }
}

@available(iOS 13.0, macOS 10.15, *)
extension RoomBrowser
{
    /// The nearby list each time it changes.
    public var updates: AsyncStream<[RoomListing]> {
        return AsyncStream { continuation in
            let observation = self.observe { continuation.yield($0) }
            continuation.onTermination = { _ in observation.cancel() }
        }
    }
}
#endif
