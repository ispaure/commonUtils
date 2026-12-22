# ExternalDisplay

For developers of the iOS game ports. After reading this you can show the game
picture on a USB-C or AirPlay display, full screen and paced by that display, while
touch, controller and keyboard input stay on the device; mirror a launcher there
with the pointer drawn on it; and cover the device's game area meanwhile.

Generalized from NOLF2 (`ios_window.mm`: `GameExternalView`, `GameExternalScene`;
`sdk/inc/iosexternaldisplay.h`) with FlatOut 2's background handling and cover.

## Adoption

1. Compile `src/CUExternalDisplay.m` (ARC); add `ports/Common/include`,
   `ports/ExternalDisplay/include` (the portable frame math, `CUDisplayFit.h`) and
   `apple/Ports/ExternalDisplay/include`; link `UIKit`, `QuartzCore`, `Metal` (for
   `CAMetalLayer`).
2. Info.plist: `UIApplicationSupportsMultipleScenes` YES and a scene for
   `UIWindowSceneSessionRoleExternalDisplayNonInteractive` whose delegate class is
   `CUExternalDisplaySceneDelegate` (in `AppTemplate/Info.base.plist`). Without the
   role iOS keeps mirroring the device.
3. iOS 27 presents external scenes through an accessory: call
   `[CUExternalDisplay.shared registerAccessoryWithViewController:root]` once the
   main scene's root view controller exists.
4. Each frame, the renderer asks for the layer and draws there instead of the
   device's drawable:

   ```c
   CAMetalLayer *layer = (__bridge CAMetalLayer *)CUExternalDisplayMetalLayer(true);
   if (layer) {
       CUExternalPicture p = CUExternalPictureFrame(srcW, srcH, (unsigned)layer.drawableSize.width,
                                                    (unsigned)layer.drawableSize.height, 4.0 / 3.0, 0, 0);
       /* draw the source into p's rectangle */
       CUExternalDisplaySetPicture(p, layer.drawableSize.width, layer.drawableSize.height, srcH);
   }
   ```

   `CUExternalDisplaySetPresenting(true)` while the game runs; set
   `mirrorSource` to the launcher view while it is up (the game picture then
   pauses and the display shows the launcher at 30 fps with the pointer).
5. Show a cover on the device with `[CUExternalDisplay coverViewWithText:nil]` from
   `attachmentChanged`, and forward the game pointer with
   `CUExternalDisplaySetPointer(point, inputBounds, visible)`.

## API

| Item | Purpose |
| --- | --- |
| `CUExternalPictureFrame(w, h, outW, outH, slotAspect, cropW, cropH)` | Centered picture: in a `slotAspect` slot (≤ 0: the source's own aspect), or cropped to `cropW:cropH` around the center (NOLF2 cinematics: 4:3 slot, 16:9 crop) |
| `CUExternalCropInset`, `CUAspectFitRect`, `CUExternalPointerPoint`, `CUMirrorPointerPoint`, `CUCursorPixel` | Geometry. `CUExternalDisplayGeometry.h` is self-contained, so engine code (macOS builds too) can include it by relative path |
| `CUExternalDisplayAttached`, `CUExternalDisplayMetalLayer(takeFrame)` | Attachment (connected and in the foreground) and the layer with frame pacing |
| `CUExternalDisplaySetPresenting`, `CUExternalDisplaySetPicture`, `CUExternalDisplaySetPointer` | Engine state |
| `CUExternalDisplaySetFrameCallback`, `CUExternalDisplaySetAttachmentCallback` | C callbacks per refresh and on attachment changes |
| `CUExternalDisplay.shared` | `surface` (`CUExternalDisplayView`: Metal layer at native pixels), `scene`, `presenting`, `keepsSystemMirroring`, `mirrorSource`, `mirrorFramesPerSecond`, `cursorImage`, `cursorHotspot`, blocks `surfaceConnected` (add overlays), `frameRequested`, `attachmentChanged`, `log` |
| `CUExternalDisplaySceneDelegate` | The scene delegate for Info.plist and the accessory |

Display links: iOS 27 uses `-[UIWindowScene displayLinkWithTarget:selector:]`,
earlier systems the screen's display link. An AirPlay scene sent to the background
detaches until it returns.

## Ports

- NOLF2 renders into the surface from `mtl_device.mm` and keeps its cinematic crop
  and controller guide overlay (added in `surfaceConnected`).
- FlatOut 2: `useExternalView` becomes `attachmentChanged` plus
  `CUExternalDisplayMetalLayer`; its pacer becomes `frameRequested`.
- Portal 2 moves SDL's Metal view instead of drawing into a layer: add the view to
  `surface` in `surfaceConnected` and frame it with `CUAspectFitRect`, or switch its
  Metal path to the layer API. Its OpenGL fallback cannot do either, so it sets
  `keepsSystemMirroring`: the external window then shows only while `presenting`
  or mirroring, and iOS mirrors the device otherwise.

## Verification

`tests/run_tests.sh <out>`: device and Simulator compiles, C and C++ header checks,
and the geometry host test with NOLF2's expectations. Scene connection, AirPlay and
mirroring need a manual check with a display.

For that check, the `log` block reports what the system decides, not just what the
port asks for: the TV scene's states (foreground, background, active, inactive), the
accessory registration's `available` and `enabled` on each change (iOS 27; the display
mirrors the device whenever `available` is 0), and `attached` / `detached`. A display
that flickers back to mirroring while the port stays attached shows up as
`available` changing.
