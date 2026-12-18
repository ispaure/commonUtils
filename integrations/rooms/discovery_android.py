"""Android NSD callbacks for an app's local room service, marshalled to the app's event loop."""

from android.content import Context
from android.net.nsd import NsdManager, NsdServiceInfo
from android.os import Build
from java import dynamic_proxy

from .network import android_interfaces, discovered_address, private_endpoint


def _text(entry):
    try:
        return bytes(value & 255 for value in entry).decode("ascii") if entry is not None else ""
    except (ValueError, UnicodeError):
        return ""


class NetworkServices:
    host_interfaces = staticmethod(android_interfaces)

    def __init__(self, activity, loop, service, *, label="Room discovery", validate=private_endpoint):
        self.manager = activity.getSystemService(Context.NSD_SERVICE)
        self.wifi = activity.getApplicationContext().getSystemService(Context.WIFI_SERVICE)
        self.loop = loop
        self.service = service + "."
        self.label = label
        self.validate = validate
        self.listener = self.advertisement = self.event = self.multicast = None
        self.pending = []
        self.live = set()
        self.retried = set()
        self.resolving = None

    def browse(self, event):
        self.stop_browse()
        self.event = event
        owner = self

        class BrowseListener(dynamic_proxy(NsdManager.DiscoveryListener)):
            def onDiscoveryStarted(self, service_type):
                pass

            def onStopDiscoveryFailed(self, service_type, error):
                pass

            def onDiscoveryStopped(self, service_type):
                pass

            def onStartDiscoveryFailed(self, service_type, error):
                owner.loop.call_soon_threadsafe(event, None)

            def onServiceFound(self, service):
                owner.loop.call_soon_threadsafe(owner.found, self, service)

            def onServiceLost(self, service):
                owner.loop.call_soon_threadsafe(owner.lost, self, str(service.getServiceName()))

        if self.wifi is not None:
            self.multicast = self.wifi.createMulticastLock(self.label)
            self.multicast.acquire()
        self.listener = BrowseListener()
        self.manager.discoverServices(self.service, NsdManager.PROTOCOL_DNS_SD, self.listener)

    def found(self, listener, service):
        name = str(service.getServiceName())
        if listener is self.listener and name not in self.live:
            self.live.add(name)
            self.pending.append(service)
            self.resolve_next()

    def lost(self, listener, name):
        if listener is self.listener:
            self.live.discard(name)
            self.retried.discard(name)
            self.event(name)

    def resolve_next(self):
        if not self.listener or self.resolving:
            return
        owner = self

        class ResolveListener(dynamic_proxy(NsdManager.ResolveListener)):
            def onResolveFailed(self, service, code):
                owner.loop.call_soon_threadsafe(owner.resolved, self, None)

            def onServiceResolved(self, service):
                owner.loop.call_soon_threadsafe(owner.resolved, self, service)

        while self.pending:
            service = self.pending.pop(0)
            if str(service.getServiceName()) in self.live:
                callback = ResolveListener()
                self.resolving = callback, self.listener, service
                try:
                    self.manager.resolveService(service, callback)
                except RuntimeError:
                    self.resolving = None
                    continue
                break

    def resolved(self, listener, service):
        if self.resolving is None or listener is not self.resolving[0]:
            return
        _, browse_listener, original = self.resolving
        self.resolving = None
        name = str(original.getServiceName())
        if self.listener is browse_listener and name in self.live:
            if service is not None:
                records = service.getAttributes()
                attributes = {str(key): _text(records.get(key)) for key in records.keySet().toArray()}
                addresses = [attributes["ip"]] if attributes.get("ip") else []
                hosts = service.getHostAddresses() if Build.VERSION.SDK_INT >= 34 else (service.getHost(),)
                addresses.extend(str(host.getHostAddress()) for host in hosts if host is not None)
                address = discovered_address(addresses, self.validate)
                if address and service.getPort() > 0:
                    self.event(name, name, address, int(service.getPort()), attributes)
            elif name not in self.retried:
                self.retried.add(name)
                self.pending.append(original)
        self.resolve_next()

    def stop_browse(self):
        if self.listener is not None:
            listener, self.listener = self.listener, None
            try:
                self.manager.stopServiceDiscovery(listener)
            except RuntimeError:
                pass
        self.event = None
        self.pending.clear()
        self.live.clear()
        self.retried.clear()
        if self.multicast is not None:
            self.multicast.release()
            self.multicast = None

    def publish(self, advertisement):
        self.unpublish()
        service = NsdServiceInfo()
        service.setServiceName(advertisement.name)
        service.setServiceType(self.service)
        service.setPort(advertisement.port)
        for key, value in advertisement.record.items():
            service.setAttribute(key, value)

        class Registration(dynamic_proxy(NsdManager.RegistrationListener)):
            def onServiceRegistered(self, service):
                pass

            def onRegistrationFailed(self, service, code):
                pass

            def onServiceUnregistered(self, service):
                pass

            def onUnregistrationFailed(self, service, code):
                pass

        self.advertisement = Registration()
        self.manager.registerService(service, NsdManager.PROTOCOL_DNS_SD, self.advertisement)

    def unpublish(self):
        if self.advertisement is not None:
            advertisement, self.advertisement = self.advertisement, None
            try:
                self.manager.unregisterService(advertisement)
            except RuntimeError:
                pass
