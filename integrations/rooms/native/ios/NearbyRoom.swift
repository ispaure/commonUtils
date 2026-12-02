import Foundation
import NearbyConnections

@objc(CUNearbyRoom)
final class CUNearbyRoom: NSObject, AdvertiserDelegate, DiscovererDelegate, ConnectionManagerDelegate {
    private static let radios: Set<Medium> = [.ble, .wifiLAN]
    private static let fragmentLimit = 16 * 1024
    private let service: String
    private let maxPeers: Int

    private var manager: ConnectionManager
    private var advertiser: Advertiser?
    private var discoverer: Discoverer?
    private var events = [[Any]]()
    private var overflow = false
    private var pending = Set<EndpointID>()
    private var approvals = [EndpointID: (Bool) -> Void]()
    private var confirmed = Set<EndpointID>()
    private var connected = Set<EndpointID>()
    private var transfers = [PayloadID: Int32]()

    @objc(initWithService:maxPeers:)
    init(service: String, maxPeers: Int) {
        self.service = service
        self.maxPeers = maxPeers
        self.manager = ConnectionManager(serviceID: service, strategy: .star)
        super.init()
        manager.delegate = self
    }

    @objc func available() -> Bool {
        #if targetEnvironment(simulator)
        return false
        #else
        return true
        #endif
    }

    private func event(_ kind: String, _ endpoint: String = "", _ value: String = "", _ data: Data? = nil) {
        guard !overflow else { return }
        if events.count >= 256 {
            stop()
            overflow = true
            events = [["error", "", "Nearby received too much data. Try again.", NSNull()]]
            return
        }
        events.append([kind, endpoint, value, data.map { $0 as NSData } as Any? ?? NSNull()])
    }

    @objc func poll() -> NSArray? {
        guard !events.isEmpty else { return nil }
        return events.removeFirst() as NSArray
    }

    @objc func advertise(_ label: String) {
        stop()
        let advertiser = Advertiser(connectionManager: manager)
        advertiser.delegate = self
        self.advertiser = advertiser
        advertiser.startAdvertising(using: Data(label.utf8), mediums: Self.radios) { [weak self, weak advertiser] error in
            DispatchQueue.main.async {
                guard let self, let advertiser, self.advertiser === advertiser else { return }
                if error != nil {
                    self.event("error", "", "Couldn’t open a nearby room. Check Bluetooth and permissions.")
                } else {
                    self.event("started")
                }
            }
        }
    }

    @objc func discover() {
        stop()
        let discoverer = Discoverer(connectionManager: manager)
        discoverer.delegate = self
        self.discoverer = discoverer
        discoverer.startDiscovery(mediums: Self.radios) { [weak self, weak discoverer] error in
            DispatchQueue.main.async {
                guard let self, let discoverer, self.discoverer === discoverer else { return }
                if error != nil {
                    self.event("error", "", "Couldn’t look for nearby rooms. Check Bluetooth and permissions.")
                } else {
                    self.event("started")
                }
            }
        }
    }

    @objc func pauseDiscovery() {
        // Keep this delegate alive after discovery stops. It owns the connection callbacks.
        discoverer?.stopDiscovery()
    }

    @objc(request:label:) func request(_ endpoint: String, label: String) {
        pending.insert(endpoint)
        discoverer?.requestConnection(to: endpoint, using: Data(label.utf8), mediums: Self.radios) {
            [weak self, weak discoverer] error in
            DispatchQueue.main.async {
                guard let self, let discoverer, self.discoverer === discoverer, error != nil else { return }
                self.pending.remove(endpoint)
                self.event("failed", endpoint, "Couldn’t connect to that nearby room.")
            }
        }
    }

    @objc(confirm:accepted:) func confirm(_ endpoint: String, accepted: Bool) {
        guard let verify = approvals.removeValue(forKey: endpoint) else { return }
        if accepted {
            confirmed.insert(endpoint)
        }
        verify(accepted)
    }

    @objc(send:transfer:data:) func send(_ endpoint: String, transfer: Int32, data: Data) {
        guard connected.contains(endpoint) else {
            event("send_failed", endpoint, String(transfer))
            return
        }
        let payload = PayloadID.random(in: 1...PayloadID.max)
        transfers[payload] = transfer
        _ = manager.send(data, to: [endpoint], id: payload) { [weak self, weak manager] error in
            DispatchQueue.main.async {
                guard let self, let manager, self.manager === manager, error != nil,
                      self.transfers.removeValue(forKey: payload) != nil else { return }
                self.event("send_failed", endpoint, String(transfer))
            }
        }
    }

    @objc func disconnect(_ endpoint: String) {
        confirm(endpoint, accepted: false)
        manager.disconnect(from: endpoint)
    }

    @objc func stop() {
        advertiser?.stopAdvertising()
        discoverer?.stopDiscovery()
        advertiser = nil
        discoverer = nil
        for verify in approvals.values { verify(false) }
        for endpoint in pending.union(connected) { manager.disconnect(from: endpoint) }
        manager.delegate = nil
        manager = ConnectionManager(serviceID: service, strategy: .star)
        manager.delegate = self
        pending.removeAll()
        approvals.removeAll()
        confirmed.removeAll()
        connected.removeAll()
        transfers.removeAll()
        events.removeAll()
        overflow = false
    }

    func advertiser(_ advertiser: Advertiser, didReceiveConnectionRequestFrom endpointID: EndpointID,
                    with context: Data, connectionRequestHandler: @escaping (Bool) -> Void) {
        let accepted = self.advertiser === advertiser && pending.count + connected.count < maxPeers
        if accepted { pending.insert(endpointID) }
        connectionRequestHandler(accepted)
    }

    func discoverer(_ discoverer: Discoverer, didFind endpointID: EndpointID, with context: Data) {
        if self.discoverer === discoverer, let label = String(data: context, encoding: .utf8) {
            event("found", endpointID, label)
        }
    }

    func discoverer(_ discoverer: Discoverer, didLose endpointID: EndpointID) {
        if self.discoverer === discoverer { event("lost", endpointID) }
    }

    func connectionManager(_ connectionManager: ConnectionManager, didReceive verificationCode: String,
                           from endpointID: EndpointID, verificationHandler: @escaping (Bool) -> Void) {
        guard manager === connectionManager, pending.contains(endpointID) else {
            verificationHandler(false)
            return
        }
        approvals[endpointID] = verificationHandler
        event("verify", endpointID, verificationCode)
    }

    func connectionManager(_ connectionManager: ConnectionManager, didChangeTo state: ConnectionState,
                           for endpointID: EndpointID) {
        guard manager === connectionManager else { return }
        switch state {
        case .connecting:
            break
        case .connected:
            pending.remove(endpointID)
            guard confirmed.remove(endpointID) != nil else {
                disconnect(endpointID)
                return
            }
            connected.insert(endpointID)
            event("ready", endpointID)
        case .disconnected, .rejected:
            approvals.removeValue(forKey: endpointID)
            pending.remove(endpointID)
            confirmed.remove(endpointID)
            connected.remove(endpointID)
            event("closed", endpointID)
        }
    }

    func connectionManager(_ connectionManager: ConnectionManager, didReceive data: Data, withID payloadID: PayloadID,
                           from endpointID: EndpointID) {
        guard manager === connectionManager, connected.contains(endpointID) else { return }
        if (1...Self.fragmentLimit).contains(data.count) {
            event("bytes", endpointID, "", data)
        } else {
            disconnect(endpointID)
        }
    }

    func connectionManager(_ connectionManager: ConnectionManager, didReceive stream: InputStream,
                           withID payloadID: PayloadID, from endpointID: EndpointID,
                           cancellationToken token: CancellationToken) {
        if manager === connectionManager { disconnect(endpointID) }
    }

    func connectionManager(_ connectionManager: ConnectionManager, didStartReceivingResourceWithID payloadID: PayloadID,
                           from endpointID: EndpointID, at localURL: URL, withName name: String,
                           cancellationToken token: CancellationToken) {
        if manager === connectionManager { disconnect(endpointID) }
    }

    func connectionManager(_ connectionManager: ConnectionManager, didReceiveTransferUpdate update: TransferUpdate,
                           from endpointID: EndpointID, forPayload payloadID: PayloadID) {
        guard manager === connectionManager, let transfer = transfers[payloadID] else { return }
        switch update {
        case .success:
            transfers.removeValue(forKey: payloadID)
            event("sent", endpointID, String(transfer))
        case .canceled, .failure:
            transfers.removeValue(forKey: payloadID)
            event("send_failed", endpointID, String(transfer))
        case .progress:
            break
        }
    }
}
