"""Use the shared native viewfinder for QR scans and photos, with no gallery or file-backed capture."""

import asyncio

import toga

class CameraViewfinder:
    def __init__(self, app, *, apple_photo=None):
        self.app = app
        self.apple_photo = apple_photo
        self.active = None
        self.last_caption = None

    async def permission(self):
        if toga.platform.current_platform not in ("android", "iOS"):
            return False
        return bool(await self.app.camera.request_permission() and self.app.camera.devices)

    def close(self):
        if self.active is None:
            return
        _, camera = self.active
        self.active = None
        camera.close()

    def caption(self, text):
        if self.active and text != self.last_caption:
            platform, camera = self.active
            if platform == "android":
                camera.setCaption(text)
            else:
                camera.setCaptionText(text)
            self.last_caption = text

    async def take(self, prompt):
        return await self.open(prompt, scan=False)

    async def scan(self, prompt):
        return await self.open(prompt, scan=True)

    async def open(self, prompt, *, scan):
        if self.active:
            raise ValueError("The viewfinder is already open.")
        self.last_caption = prompt
        if toga.platform.current_platform == "android":
            from java import jclass
            view = jclass("io.github.ispaure.commonutils.RoomViewfinder")(self.app._impl.native, prompt, scan)
            self.active = "android", view
            try:
                view.show()
                while not view.isFinished():
                    await asyncio.sleep(.05)
                if not self.active or self.active[1] is not view:
                    return None
                if view.getError():
                    raise ValueError(str(view.getError()))
                if scan:
                    invite = view.getInvite()
                    return str(invite) if invite is not None else None
                result = view.getPrint()
                return bytes(result) if result is not None else None
            finally:
                view.close()
                if self.active and self.active[1] is view:
                    self.active = None
        if toga.platform.current_platform != "iOS":
            raise ValueError("Camera access is unavailable on this device.")
        from rubicon.objc import ObjCClass

        view = ObjCClass("CURoomViewfinder").alloc().init()
        self.active = "iOS", view
        try:
            window = self.app.main_window._impl.native
            if scan:
                view.openScannerInWindow(window, caption=prompt)
            else:
                view.openInWindow(window, caption=prompt)
            while not view.finished:
                await asyncio.sleep(.05)
            if not self.active or self.active[1] is not view:
                return None
            if view.failure:
                raise ValueError(str(view.failure))
            if scan:
                return str(view.invite) if view.invite else None
            return self.apple_photo(view.capturedImage) if view.capturedImage else None
        finally:
            view.close()
            if self.active and self.active[1] is view:
                self.active = None


def apple_image_png(image, edge):
    """PNG bytes of a UIImage, upright and at most ``edge`` points on its longer side.

    UIImage drawing applies camera orientation. Standard range and an opaque
    context produce phone-size RGB pixels even for wide-gamut, high-density input.
    Pass ``functools.partial(apple_image_png, edge=...)`` as ``apple_photo``.
    """
    from ctypes import c_void_p

    from rubicon.objc import Block, CGRect, CGSize, ObjCClass
    from toga_iOS.images import nsdata_to_bytes

    scale = min(1., edge / max(image.size.width, image.size.height))
    size = CGSize(max(1, round(image.size.width * scale)), max(1, round(image.size.height * scale)))
    fmt = ObjCClass("UIGraphicsImageRendererFormat").alloc().init()
    fmt.scale = 1.
    fmt.opaque = True
    fmt.preferredRange = 2  # UIGraphicsImageRendererFormatRangeStandard
    renderer = ObjCClass("UIGraphicsImageRenderer").alloc().initWithSize(size, format=fmt)

    def draw(context):
        image.drawInRect(CGRect((0, 0), size))

    return nsdata_to_bytes(renderer.PNGDataWithActions(Block(draw, None, c_void_p)))
