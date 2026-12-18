//
//  RoomBrowser.swift
//  CommonRooms
//
//  Lists the rooms advertised nearby. iOS 13 and later use NWBrowser; iOS 12 (and any
//  build compiled with COMMONUTILS_LEGACY_IOS) uses NetServiceBrowser, resolving each
//  service once for its TXT record. Both list the same rooms with the same values.
//
//  Legacy-safe: the NWBrowser path is behind #available and compiles out with the flag.
//

import Foundation
import Network

public final class RoomBrowser
{
    public let configuration: RoomConfiguration
    /// Room names left out of the list (this device's own room). Set on the callback queue.
    public var excludedNames: Set<String> = []
    /// Only rooms of the configuration's app (TXT "a"); rooms that do not say are kept.
    public var onlySameApp = true

    private let callbackQueue: DispatchQueue
    private let observers = RoomObservers<[RoomListing]>()
    private var engine: RoomBrowserEngine?
    private var latest: [RoomListing] = []
    private var generation = 0
    private let lock = NSLock()

    public init(configuration: RoomConfiguration, callbackQueue: DispatchQueue = .main)
    {
        self.configuration = configuration
        self.callbackQueue = callbackQueue
    }

    /// Calls `handler` with the whole list each time it changes.
    public func observe(_ handler: @escaping ([RoomListing]) -> Void) -> RoomObservation
    {
        return self.observers.add(handler)
    }

    /// The latest list.
    public var rooms: [RoomListing] {
        self.lock.lock()
        defer { self.lock.unlock() }
        return self.latest
    }

    public var isBrowsing: Bool { return self.engine != nil }

    /// Starts browsing (again). Call on the main thread.
    public func start()
    {
        self.stop()
        let generation = self.generation
        let update: ([RoomListing]) -> Void = { [weak self] found in self?.update(found, generation: generation) }
        let engine: RoomBrowserEngine
        #if COMMONUTILS_LEGACY_IOS
        engine = RoomServiceBrowser(configuration: self.configuration, update: update)
        #else
        if #available(iOS 13.0, macOS 10.15, *)
        {
            engine = RoomNetworkBrowser(configuration: self.configuration, update: update)
        }
        else
        {
            engine = RoomServiceBrowser(configuration: self.configuration, update: update)
        }
        #endif
        self.engine = engine
        engine.start()
    }

    /// Stops browsing and empties the list. Call on the main thread.
    public func stop()
    {
        self.engine?.stop()
        self.engine = nil
        self.generation += 1
        self.update([], generation: self.generation)
    }

    /// Filters and publishes on the callback queue, where `excludedNames` is set.
    private func update(_ found: [RoomListing], generation: Int)
    {
        self.callbackQueue.async {
            guard generation == self.generation else { return }
            let rooms = found.filter { listing in
                !self.excludedNames.contains(listing.name)
                    && (!self.onlySameApp || listing.appID == nil || listing.appID == self.configuration.appID)
            }.sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
            self.lock.lock()
            let changed = rooms != self.latest
            self.latest = rooms
            self.lock.unlock()
            if changed { self.observers.notify(rooms) }
        }
    }
}

protocol RoomBrowserEngine: AnyObject
{
    func start()
    func stop()
}

#if !COMMONUTILS_LEGACY_IOS
@available(iOS 13.0, macOS 10.15, *)
final class RoomNetworkBrowser: RoomBrowserEngine
{
    private let configuration: RoomConfiguration
    private let update: ([RoomListing]) -> Void
    private let queue = DispatchQueue(label: "commonUtils.rooms.browser")
    private var browser: NWBrowser?

    init(configuration: RoomConfiguration, update: @escaping ([RoomListing]) -> Void)
    {
        self.configuration = configuration
        self.update = update
    }

    func start()
    {
        let browser = NWBrowser(for: .bonjourWithTXTRecord(type: self.configuration.serviceType, domain: nil),
                                using: RoomNetworkTransport.parameters(for: self.configuration))
        browser.browseResultsChangedHandler = { [weak self] results, _ in
            let rooms = results.compactMap { result -> RoomListing? in
                guard case let .service(name, type, domain, _) = result.endpoint else { return nil }
                var attributes: [String: String] = [:]
                if case let .bonjour(record) = result.metadata { attributes = record.dictionary }
                return RoomListing(name: name, attributes: attributes, endpoint: .service(name: name, type: type, domain: domain))
            }
            self?.update(rooms)
        }
        browser.stateUpdateHandler = { state in
            if case let .failed(error) = state { NSLog("CommonRooms: browsing failed: %@", "\(error)") }
        }
        browser.start(queue: self.queue)
        self.browser = browser
    }

    func stop()
    {
        self.browser?.browseResultsChangedHandler = nil
        self.browser?.cancel()
        self.browser = nil
    }
}
#endif

/// NetServiceBrowser, for iOS 12. Runs on the main run loop.
final class RoomServiceBrowser: NSObject, RoomBrowserEngine, NetServiceBrowserDelegate, NetServiceDelegate
{
    private let configuration: RoomConfiguration
    private let update: ([RoomListing]) -> Void
    private let browser = NetServiceBrowser()
    private var services: [String: NetService] = [:]
    private var attributes: [String: [String: String]] = [:]

    init(configuration: RoomConfiguration, update: @escaping ([RoomListing]) -> Void)
    {
        self.configuration = configuration
        self.update = update
        super.init()
    }

    func start()
    {
        self.browser.delegate = self
        self.browser.includesPeerToPeer = self.configuration.includesPeerToPeer
        let type = self.configuration.serviceType.hasSuffix(".") ? self.configuration.serviceType : self.configuration.serviceType + "."
        self.browser.searchForServices(ofType: type, inDomain: "local.")
    }

    func stop()
    {
        self.browser.delegate = nil
        self.browser.stop()
        for service in self.services.values
        {
            service.delegate = nil
            service.stop()
        }
        self.services.removeAll()
        self.attributes.removeAll()
    }

    private func publish()
    {
        let type = self.configuration.serviceType
        let rooms = self.services.values.map { service in
            RoomListing(name: service.name, attributes: self.attributes[service.name] ?? [:],
                        endpoint: .service(name: service.name, type: type, domain: service.domain))
        }
        self.update(rooms)
    }

    func netServiceBrowser(_ browser: NetServiceBrowser, didFind service: NetService, moreComing: Bool)
    {
        self.services[service.name] = service
        service.delegate = self
        service.includesPeerToPeer = self.configuration.includesPeerToPeer
        service.resolve(withTimeout: 5)
        if !moreComing { self.publish() }
    }

    func netServiceBrowser(_ browser: NetServiceBrowser, didRemove service: NetService, moreComing: Bool)
    {
        self.services[service.name]?.stop()
        self.services[service.name] = nil
        self.attributes[service.name] = nil
        if !moreComing { self.publish() }
    }

    func netServiceBrowser(_ browser: NetServiceBrowser, didNotSearch errorDict: [String: NSNumber])
    {
        NSLog("CommonRooms: browsing failed: %@", errorDict)
    }

    func netServiceDidResolveAddress(_ sender: NetService)
    {
        self.readRecord(of: sender, data: sender.txtRecordData())
    }

    func netService(_ sender: NetService, didUpdateTXTRecord data: Data)
    {
        self.readRecord(of: sender, data: data)
    }

    private func readRecord(of service: NetService, data: Data?)
    {
        guard let data = data else { return }
        var values: [String: String] = [:]
        for (key, value) in NetService.dictionary(fromTXTRecord: data)
        {
            values[key] = String(data: value, encoding: .utf8) ?? ""
        }
        self.attributes[service.name] = values
        self.publish()
    }
}
