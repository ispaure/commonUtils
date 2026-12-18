@import Foundation;
@import Network;
#include <arpa/inet.h>
#include <ifaddrs.h>
#include <net/if.h>

// Observe the active path only while the app is hosting or joining a local room.
@interface CURoomNetwork : NSObject
- (NSString *)network;
- (NSString *)networkForAddress:(NSString *)address;
- (void)close;
@end

@implementation CURoomNetwork {
    nw_path_monitor_t _monitor;
    NSInteger _generation;
    NSString *_interface;
}
- (instancetype)init {
    if ((self = [super init])) {
        _monitor = nw_path_monitor_create();
        __weak CURoomNetwork *weakSelf = self;
        nw_path_monitor_set_update_handler(_monitor, ^(nw_path_t path) {
            CURoomNetwork *owner = weakSelf;
            if (!owner) return;
            __block NSString *selected = nil;
            if (nw_path_get_status(path) == nw_path_status_satisfied && nw_path_has_ipv4(path)) {
                nw_path_enumerate_interfaces(path, ^bool(nw_interface_t interface) {
                    nw_interface_type_t kind = nw_interface_get_type(interface);
                    if ((kind == nw_interface_type_wifi || kind == nw_interface_type_wired)
                        && nw_path_uses_interface_type(path, kind)) {
                        selected = [NSString stringWithUTF8String:nw_interface_get_name(interface)];
                        return false;
                    }
                    return true;
                });
            }
            @synchronized(owner) {
                owner->_interface = selected;
                owner->_generation++;
            }
        });
        nw_path_monitor_set_queue(_monitor, dispatch_queue_create("commonutils.room.network", DISPATCH_QUEUE_SERIAL));
        nw_path_monitor_start(_monitor);
    }
    return self;
}
- (NSString *)network {
    return [self networkForAddress:nil];
}
- (NSString *)networkForAddress:(NSString *)address {
    @synchronized(self) {
        struct ifaddrs *head = NULL;
        if (getifaddrs(&head) != 0) return nil;
        NSString *result = nil, *hotspot = nil;
        for (struct ifaddrs *item = head; item; item = item->ifa_next) {
            if (!item->ifa_addr || !item->ifa_netmask || item->ifa_addr->sa_family != AF_INET ||
                !(item->ifa_flags & IFF_UP)) continue;
            BOOL active = _interface && !strcmp(item->ifa_name, _interface.UTF8String);
            BOOL bridge = !strncmp(item->ifa_name, "bridge", 6);
            if (!active && !bridge) continue;
            char ip[INET_ADDRSTRLEN], mask[INET_ADDRSTRLEN];
            if (inet_ntop(AF_INET, &((struct sockaddr_in *)item->ifa_addr)->sin_addr, ip, sizeof(ip))
                && inet_ntop(AF_INET, &((struct sockaddr_in *)item->ifa_netmask)->sin_addr, mask, sizeof(mask))) {
                if (address && strcmp(ip, address.UTF8String)) continue;
                NSString *network = [NSString stringWithFormat:@"%ld/%s/%s", (long)_generation, ip, mask];
                if (active) {
                    result = network;
                    break;
                }
                if (!hotspot) hotspot = network;
            }
        }
        freeifaddrs(head);
        return result ?: hotspot;
    }
}
- (void)close { nw_path_monitor_cancel(_monitor); }
@end
