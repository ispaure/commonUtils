package io.github.ispaure.commonutils.ports.display

import io.github.ispaure.commonutils.ports.CorePorts

/** Where the game picture goes on a display, in output pixels, and the source rows cropped top and bottom. */
data class PictureFrame(val x: Double, val y: Double, val width: Double, val height: Double, val inset: Int)

/** The picture-frame math of `CUDisplayFit.h` (the C core), the same on every platform. */
object DisplayFit {
    /**
     * Where a [width] × [height] source goes on an [outputWidth] × [outputHeight] display
     * (`CUExternalPictureFrame`): centered in a slot of [slotAspect] (≤ 0: the source's own
     * aspect), pillarboxed inside it; with a crop aspect ([cropWidth] > 0) the source is
     * cropped to it and fills a slot of that aspect.
     */
    fun pictureFrame(width: Int, height: Int, outputWidth: Int, outputHeight: Int, slotAspect: Double = 0.0,
                     cropWidth: Int = 0, cropHeight: Int = 0): PictureFrame {
        CorePorts.load()
        val values = nativePictureFrame(width, height, outputWidth, outputHeight, slotAspect, cropWidth, cropHeight)
        return PictureFrame(values[0], values[1], values[2], values[3], values[4].toInt())
    }

    @JvmStatic private external fun nativePictureFrame(width: Int, height: Int, outputWidth: Int, outputHeight: Int,
                                                       slotAspect: Double, cropWidth: Int, cropHeight: Int): DoubleArray
}
