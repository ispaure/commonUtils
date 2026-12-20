//
//  RoomNetworkTransport.swift
//  CommonRooms
//
//  The real transport: TCP over Network.framework, the room advertised with Bonjour.
//  NWListener and NWConnection exist since iOS 12, so both builds use this file.
//
//  Legacy-safe: Network.framework APIs from iOS 12 only.
//

import Foundation
import Network

public struct RoomNetworkTransport: RoomTransport
{
    public init() {}

    /// TCP with Nagle off (moves arrive at once) and keepalives, so a phone that went away is
    /// noticed within about 11 seconds.
    public static func parameters(for configuration: RoomConfiguration) -> NWParameters
    {
        let tcp = NWProtocolTCP.Options()
        tcp.noDelay = true
        tcp.enableKeepalive = true
        tcp.keepaliveIdle = 5
        tcp.keepaliveInterval = 2
        tcp.keepaliveCount = 3
        let parameters = NWParameters(tls: nil, tcp: tcp)
        parameters.includePeerToPeer = configuration.includesPeerToPeer
        // Lets a room reopen on its old port right after iOS closed it.
        parameters.allowLocalEndpointReuse = true
        return parameters
    }

    public func makeListener(configuration: RoomConfiguration, port: UInt16?, serviceName: String,
                             txt: [String: String]) throws -> RoomListener
    {
        let parameters = RoomNetworkTransport.parameters(for: configuration)
        let listener: NWListener
        if let port = port, let value = NWEndpoint.Port(rawValue: port)
        {
            listener = try NWListener(using: parameters, on: value)
        }
        else
        {
            listener = try NWListener(using: parameters)
        }
        var record: [String: Data] = [:]
        for (key, value) in txt { record[key] = Data(value.utf8) }
        listener.service = NWListener.Service(name: serviceName, type: configuration.serviceType, domain: nil,
                                              txtRecord: NetService.data(fromTXTRecord: record))
        return RoomNetworkListener(listener: listener, maximumSize: configuration.maximumMessageSize)
    }

    public func makeLink(to endpoint: RoomEndpoint, configuration: RoomConfiguration) -> RoomLink
    {
        let target: NWEndpoint
        switch endpoint
        {
        case .relay:
            return UnavailableRoomLink()
        case let .address(host, port):
            target = .hostPort(host: NWEndpoint.Host(host), port: NWEndpoint.Port(rawValue: port) ?? .any)
        case let .service(name, type, domain):
            target = .service(name: name, type: type, domain: domain, interface: nil)
        }
        let connection = NWConnection(to: target, using: RoomNetworkTransport.parameters(for: configuration))
        return RoomNetworkLink(connection: connection, maximumSize: configuration.maximumMessageSize)
    }
}

final class RoomNetworkListener: RoomListener
{
    var onEvent: ((RoomListenerEvent) -> Void)?
    private let listener: NWListener
    private let maximumSize: Int
    private var reportedReady = false

    init(listener: NWListener, maximumSize: Int)
    {
        self.listener = listener
        self.maximumSize = maximumSize
    }

    func start(queue: DispatchQueue)
    {
        self.listener.stateUpdateHandler = { [weak self] state in
            guard let self = self else { return }
            switch state
            {
            case .ready:
                guard !self.reportedReady, let port = self.listener.port?.rawValue else { return }
                self.reportedReady = true
                self.onEvent?(.ready(port: port))
            case .failed(let error):
                self.onEvent?(.failed(error))
                self.listener.cancel()
            default:
                break
            }
        }
        self.listener.newConnectionHandler = { [weak self] connection in
            guard let self = self else {
                connection.cancel()
                return
            }
            self.onEvent?(.link(RoomNetworkLink(connection: connection, maximumSize: self.maximumSize)))
        }
        self.listener.start(queue: queue)
    }

    func stop()
    {
        self.onEvent = nil
        self.listener.stateUpdateHandler = nil
        self.listener.newConnectionHandler = nil
        self.listener.cancel()
    }
}

final class RoomNetworkLink: RoomLink
{
    var onEvent: ((RoomLinkEvent) -> Void)?
    private let connection: NWConnection
    private var decoder: RoomFrameDecoder
    private var isFinished = false
    private var isClosing = false
    private var queue: DispatchQueue?

    init(connection: NWConnection, maximumSize: Int)
    {
        self.connection = connection
        self.decoder = RoomFrameDecoder(maximumSize: maximumSize)
    }

    func start(queue: DispatchQueue)
    {
        self.queue = queue
        self.connection.stateUpdateHandler = { [weak self] state in
            guard let self = self else { return }
            switch state
            {
            case .ready:
                self.onEvent?(.ready)
                self.receive()
            case .waiting:
                self.onEvent?(.waiting)
            case .failed(let error):
                self.finish(error)
            case .cancelled:
                self.finish(nil)
            default:
                break
            }
        }
        self.connection.start(queue: queue)
    }

    func send(_ payload: Data)
    {
        guard !self.isFinished, !self.isClosing else { return }
        self.connection.send(content: RoomFraming.frame(payload), completion: .idempotent)
    }

    func close()
    {
        guard !self.isFinished, !self.isClosing else { return }
        self.isClosing = true
        // Send what is queued, then the end of the stream, then cancel; give up after a second.
        let connection = self.connection
        connection.send(content: nil, contentContext: .finalMessage, isComplete: true, completion: .contentProcessed({ _ in
            connection.cancel()
        }))
        self.queue?.asyncAfter(deadline: .now() + 1) { connection.cancel() }
    }

    private func receive()
    {
        self.connection.receive(minimumIncompleteLength: 1, maximumLength: 64 * 1024) { [weak self] data, _, isComplete, error in
            guard let self = self, !self.isFinished else { return }
            if let data = data, !data.isEmpty
            {
                do
                {
                    for payload in try self.decoder.append(data)
                    {
                        self.onEvent?(.received(payload))
                        if self.isFinished { return }
                    }
                }
                catch
                {
                    self.finish(error)
                    self.connection.cancel()
                    return
                }
            }
            if let error = error
            {
                self.finish(error)
                self.connection.cancel()
            }
            else if isComplete
            {
                self.finish(nil)
                self.connection.cancel()
            }
            else
            {
                self.receive()
            }
        }
    }

    private func finish(_ error: Error?)
    {
        guard !self.isFinished else { return }
        self.isFinished = true
        let handler = self.onEvent
        self.onEvent = nil
        self.connection.stateUpdateHandler = nil
        handler?(.closed(error))
    }
}
