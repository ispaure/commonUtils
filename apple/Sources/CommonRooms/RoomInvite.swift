//
//  RoomInvite.swift
//  CommonRooms
//
//  The invitation a host shows as a QR code or shares as a link:
//      <scheme>://join/<IPv4>:<port>?v=1&n=<host name>&k=<room key>[&<app fields>]
//  The scheme is the app's own (sarahmon, bobmorane…), so the camera opens the right app.
//  v is the invite format (missing means 1); n and k are optional; any other query item
//  is the app's.
//
//  Legacy-safe: Foundation only.
//

import Foundation

public struct RoomInvite: Equatable
{
    /// The invite format this build writes.
    public static let currentVersion = 1

    public var scheme: String
    public var host: String
    public var port: UInt16
    /// The host player's name, shown before joining.
    public var name: String
    /// The room key, proven (never sent) when joining. Empty for an address typed by hand.
    public var key: String
    /// The invite format the link was written in.
    public var version: Int
    /// The app's own fields (for example Sarahmon's "s": "gba").
    public var fields: [String: String]
    public private(set) var relayTicket: RoomRelayTicket?

    public init(scheme: String, host: String, port: UInt16, name: String = "", key: String = "",
                fields: [String: String] = [:], version: Int = RoomInvite.currentVersion)
    {
        self.scheme = scheme.lowercased()
        self.host = host
        self.port = port
        self.name = name
        self.key = key
        self.fields = fields
        self.version = version
    }

    public init(scheme: String, ticket: RoomRelayTicket, name: String = "") {
        self.init(scheme: scheme, host: "", port: 0, name: name)
        self.relayTicket = ticket
    }

    /// Where to connect.
    public var endpoint: RoomEndpoint {
        if let ticket = self.relayTicket { return .relay(ticket) }
        return .address(host: self.host, port: self.port)
    }

    /// What to call the room before joining: the host's name, else its address.
    public var label: String { return self.name.isEmpty ? self.endpoint.description : self.name }

    public var url: URL { self.link(includeName: true, includeDefaultVersion: true) }

    /// A shorter link for the camera. The room key and all application fields
    /// stay intact. The receiver can use the address until it learns the room name.
    public var scanURL: URL { self.link(includeName: false, includeDefaultVersion: false) }

    private func link(includeName: Bool, includeDefaultVersion: Bool) -> URL {
        if let ticket = self.relayTicket { return ticket.url(scheme: self.scheme) }
        var components = URLComponents()
        components.scheme = self.scheme
        components.host = "join"
        components.path = "/\(self.host):\(self.port)"
        var items: [URLQueryItem] = []
        if includeDefaultVersion || self.version != 1 { items.append(URLQueryItem(name: "v", value: String(self.version))) }
        if includeName && !self.name.isEmpty { items.append(URLQueryItem(name: "n", value: self.name)) }
        if !self.key.isEmpty { items.append(URLQueryItem(name: "k", value: self.key)) }
        for name in self.fields.keys.sorted() where !RoomInvite.reservedFields.contains(name)
        {
            items.append(URLQueryItem(name: name, value: self.fields[name]))
        }
        components.queryItems = items.isEmpty ? nil : items
        // Every part above is valid for URLComponents, so this cannot fail.
        return components.url ?? URL(string: "\(self.scheme)://join/\(self.host):\(self.port)")!
    }

    static let reservedFields: Set<String> = ["v", "n", "k"]

    /// Reads an invite link for `scheme`.
    public init?(url: URL, scheme: String, webPage: URL? = nil)
    {
        let native = url.scheme?.lowercased() == scheme.lowercased() && url.host == "invite"
            && (url.path.isEmpty || url.path == "/") && url.port == nil
        let web = webPage.map {
            $0.scheme == "https" && url.scheme == $0.scheme && url.host == $0.host
                && url.port == $0.port && url.path == $0.path
        } ?? false
        if native || web {
            guard url.query == nil, url.user == nil, url.password == nil, let token = url.fragment else { return nil }
            if let ticket = RoomRelayTicket(token: token) {
                self.init(scheme: scheme, ticket: ticket)
                return
            }
            guard token.first == "l", let bytes = RoomRelayTicket.decode(String(token.dropFirst())),
                  let text = String(data: bytes, encoding: .utf8), let link = URL(string: text),
                  link.host == "join", let invite = RoomInvite(url: link, scheme: scheme) else { return nil }
            self = invite
            return
        }
        guard url.scheme?.lowercased() == scheme.lowercased(), url.host?.lowercased() == "join",
              let components = URLComponents(url: url, resolvingAgainstBaseURL: false) else { return nil }

        let location = String(components.path.drop(while: { $0 == "/" }))
        guard let address = RoomInvite.hostAndPort(location) else { return nil }

        var fields: [String: String] = [:]
        for item in components.queryItems ?? [] where fields[item.name] == nil
        {
            fields[item.name] = item.value ?? ""
        }
        let version = fields["v"].flatMap { Int($0) } ?? 1
        let name = fields["n"] ?? ""
        let key = fields["k"] ?? ""
        for reserved in RoomInvite.reservedFields { fields[reserved] = nil }
        self.init(scheme: scheme, host: address.host, port: address.port, name: name, key: key, fields: fields, version: version)
    }

    /// Accepts a pasted invite link (alone or inside a shared message) or a bare
    /// "192.168.1.4:4242" typed by hand.
    public init?(text: String, scheme: String, webPage: URL? = nil)
    {
        let words = text.split(whereSeparator: { $0.isWhitespace || $0 == "<" || $0 == ">" || $0 == "\"" || $0 == "'" })
        for word in words {
            guard let url = URL(string: String(word)), let invite = RoomInvite(url: url, scheme: scheme, webPage: webPage)
            else { continue }
            self = invite
            return
        }

        let candidates = words.compactMap { RoomInvite.hostAndPort(String($0)) }
        guard candidates.count == 1, let address = candidates.first else { return nil }
        self.init(scheme: scheme, host: address.host, port: address.port)
    }

    /// "a.b.c.d:port" with a dotted IPv4 address and a non-zero port.
    public static func hostAndPort(_ text: String) -> (host: String, port: UInt16)?
    {
        let parts = text.split(separator: ":", omittingEmptySubsequences: false)
        guard parts.count == 2, let port = UInt16(parts[1]), port > 0 else { return nil }

        let octets = parts[0].split(separator: ".", omittingEmptySubsequences: false)
        guard octets.count == 4, octets.allSatisfy({ !$0.isEmpty && $0.count <= 3 && UInt8($0) != nil }) else { return nil }
        return (String(parts[0]), port)
    }
}
