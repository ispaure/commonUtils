//
//  RoomLocalAddress.swift
//  CommonRooms
//
//  This device's IPv4 address on the local network, for the invite.
//
//  Legacy-safe: getifaddrs.
//

import Foundation

public enum RoomLocalAddress
{
    /// One IPv4 address of a network interface that is up.
    public struct Interface: Equatable
    {
        public var name: String
        public var address: String

        public init(name: String, address: String)
        {
            self.name = name
            self.address = address
        }
    }

    /// The address guests should use. A Personal Hotspot's (bridge*) wins over Wi-Fi (en0),
    /// because a guest on the hotspot can only reach that one; then any other en* interface.
    /// Private (RFC 1918) and link-local addresses win over public ones (some campus Wi-Fi
    /// hands those out). Cellular interfaces never count. Nil with no local network.
    public static func current() -> String?
    {
        return self.preferred(among: self.interfaces())
    }

    /// The choice `current()` makes, for a given list of interfaces.
    public static func preferred(among interfaces: [Interface]) -> String?
    {
        let local = interfaces.filter { self.isLocal($0.address) }
        return self.byInterface(local) ?? self.byInterface(interfaces)
    }

    private static func byInterface(_ interfaces: [Interface]) -> String?
    {
        if let hotspot = interfaces.first(where: { $0.name.hasPrefix("bridge") }) { return hotspot.address }
        if let wifi = interfaces.first(where: { $0.name == "en0" }) { return wifi.address }
        return interfaces.first(where: { $0.name.hasPrefix("en") })?.address
    }

    /// Whether `address` is a private or link-local IPv4 address.
    public static func isLocal(_ address: String) -> Bool
    {
        let octets = address.split(separator: ".").compactMap { UInt8($0) }
        guard octets.count == 4 else { return false }
        switch (octets[0], octets[1])
        {
        case (10, _): return true
        case (172, 16...31): return true
        case (192, 168): return true
        case (169, 254): return true
        default: return false
        }
    }

    /// Every IPv4 address of an interface that is up, loopback excluded, in system order.
    public static func interfaces() -> [Interface]
    {
        var first: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&first) == 0, let start = first else { return [] }
        defer { freeifaddrs(first) }

        var found: [Interface] = []
        var pointer: UnsafeMutablePointer<ifaddrs>? = start
        while let current = pointer
        {
            let entry = current.pointee
            pointer = entry.ifa_next
            guard let address = entry.ifa_addr, address.pointee.sa_family == UInt8(AF_INET),
                  (entry.ifa_flags & UInt32(IFF_UP)) != 0, (entry.ifa_flags & UInt32(IFF_LOOPBACK)) == 0 else { continue }

            var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            guard getnameinfo(address, socklen_t(address.pointee.sa_len), &host, socklen_t(host.count), nil, 0, NI_NUMERICHOST) == 0 else { continue }
            let name = String(cString: entry.ifa_name)
            if !found.contains(where: { $0.name == name })
            {
                found.append(Interface(name: name, address: String(cString: host)))
            }
        }
        return found
    }
}
