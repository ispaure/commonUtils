//
//  RoomObservers.swift
//  CommonRooms
//
//  Several listeners for one host or guest (the lobby screen and the game, say), each
//  told on the callback queue until it cancels or its token goes away.
//
//  Legacy-safe: Foundation only.
//

import Foundation

/// Keeps an observation alive. Cancel it, or let it go, to stop the events.
public final class RoomObservation
{
    private var cancellation: (() -> Void)?

    /// An observation that runs `cancellation` once, when cancelled or released.
    public init(_ cancellation: @escaping () -> Void)
    {
        self.cancellation = cancellation
    }

    public func cancel()
    {
        let cancellation = self.cancellation
        self.cancellation = nil
        cancellation?()
    }

    deinit
    {
        self.cancel()
    }
}

final class RoomObservers<Event>
{
    private let lock = NSLock()
    private var handlers: [Int: (Event) -> Void] = [:]
    private var nextID = 0

    func add(_ handler: @escaping (Event) -> Void) -> RoomObservation
    {
        self.lock.lock()
        self.nextID += 1
        let id = self.nextID
        self.handlers[id] = handler
        self.lock.unlock()
        return RoomObservation { [weak self] in
            guard let self = self else { return }
            self.lock.lock()
            self.handlers[id] = nil
            self.lock.unlock()
        }
    }

    /// Tells every handler, on `queue`, or right here when it is nil.
    func notify(_ event: Event, on queue: DispatchQueue?)
    {
        if let queue = queue
        {
            queue.async { self.notify(event) }
        }
        else
        {
            self.notify(event)
        }
    }

    func notify(_ event: Event)
    {
        self.lock.lock()
        let handlers = self.handlers.sorted { $0.key < $1.key }.map { $0.value }
        self.lock.unlock()
        for handler in handlers { handler(event) }
    }
}
