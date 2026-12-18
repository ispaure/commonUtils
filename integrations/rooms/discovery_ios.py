"""Bonjour (NSNetService) publisher and browser for an app's local room service."""

from socket import AF_INET

from rubicon.objc import ObjCClass, objc_method, objc_property
from toga_iOS.images import nsdata_to_bytes

from .network import apple_interfaces, discovered_address, private_endpoint


class CURoomBonjourDelegate(ObjCClass("NSObject")):
    owner = objc_property(object, weak=True)

    @objc_method
    def netServiceBrowser_didFindService_moreComing_(self, browser, service, more: bool) -> None:
        if self.owner is not None and browser == self.owner.browser:
            self.owner.found(service)

    @objc_method
    def netServiceBrowser_didRemoveService_moreComing_(self, browser, service, more: bool) -> None:
        if self.owner is not None and browser == self.owner.browser:
            self.owner.lost(service)

    @objc_method
    def netServiceBrowser_didNotSearch_(self, browser, code) -> None:
        if self.owner is not None and browser == self.owner.browser and self.owner.event:
            self.owner.event(None)

    @objc_method
    def netServiceDidResolveAddress_(self, service) -> None:
        if self.owner is not None:
            self.owner.resolved(service)

    @objc_method
    def netService_didNotResolve_(self, service, error) -> None:
        if self.owner is not None:
            self.owner.retry(service)

    @objc_method
    def netService_didUpdateTXTRecordData_(self, service, record) -> None:
        if self.owner is not None:
            self.owner.resolved(service, record)


class Bonjour:
    host_interfaces = staticmethod(apple_interfaces)

    def __init__(self, service, *, validate=private_endpoint):
        self.service = service + "."
        self.validate = validate
        self.browser = self.advertisement = self.event = None
        self.delegate = CURoomBonjourDelegate.alloc().init()
        self.delegate.owner = self
        self.pending = {}
        self.retried = set()

    @staticmethod
    def key(service):
        return str(service.name), str(service.domain), str(service.type)

    def browse(self, event):
        self.stop_browse()
        self.event = event
        self.browser = ObjCClass("NSNetServiceBrowser").alloc().init()
        self.browser.delegate = self.delegate
        self.browser.searchForServicesOfType(self.service, inDomain="local.")

    def found(self, service):
        key = self.key(service)
        if key not in self.pending:
            self.pending[key] = service
            service.delegate = self.delegate
            service.resolveWithTimeout(5)

    def lost(self, service):
        key = self.key(service)
        old = self.pending.pop(key, None)
        self.retried.discard(key)
        if old is not None:
            old.delegate = None
            old.stopMonitoring()
            old.stop()
        if self.event:
            self.event(key)

    def retry(self, service):
        key = self.key(service)
        if self.event and self.pending.get(key) == service and key not in self.retried:
            self.retried.add(key)
            service.resolveWithTimeout(5)

    def resolved(self, service, updated_record=None):
        key = self.key(service)
        if not self.event or self.pending.get(key) != service:
            return
        if updated_record is None:
            service.startMonitoring()
        record = updated_record if updated_record is not None else service.TXTRecordData()
        fields = ObjCClass("NSNetService").dictionaryFromTXTRecordData(record) if record is not None else None
        attributes = {}
        keys = fields.allKeys if fields is not None else ()
        if callable(keys):
            keys = keys()
        for name in keys or ():
            data = fields.objectForKey(name)
            try:
                if data is not None:
                    attributes[str(name)] = nsdata_to_bytes(data).decode("ascii")
            except (UnicodeError, ValueError):
                pass
        addresses = [attributes["ip"]] if attributes.get("ip") else []
        resolved = service.addresses
        if callable(resolved):
            resolved = resolved()
        for data in resolved or ():
            raw = nsdata_to_bytes(data)
            if len(raw) >= 8 and raw[1] == AF_INET:
                addresses.append(".".join(map(str, raw[4:8])))
        address = discovered_address(addresses, self.validate)
        if address and int(service.port) > 0:
            self.event(key, str(service.name), address, int(service.port), attributes)

    def stop_browse(self):
        self.event = None
        if self.browser is not None:
            self.browser.delegate = None
            self.browser.stop()
            self.browser = None
        for service in self.pending.values():
            service.delegate = None
            service.stopMonitoring()
            service.stop()
        self.pending.clear()
        self.retried.clear()

    def publish(self, advertisement):
        self.unpublish()
        factory = ObjCClass("NSNetService")
        self.advertisement = factory.alloc().initWithDomain("local.", type=self.service,
                                                            name=advertisement.name, port=advertisement.port)
        string = ObjCClass("NSString").stringWithString
        record = {key: string(value).dataUsingEncoding(4) for key, value in advertisement.record.items()}
        self.advertisement.setTXTRecordData(factory.dataFromTXTRecordDictionary(record))
        self.advertisement.publish()

    def unpublish(self):
        if self.advertisement is not None:
            self.advertisement.stop()
            self.advertisement = None
