package io.github.ispaure.commonutils.ports

import java.util.concurrent.atomic.AtomicLong

/**
 * Progress and cancellation of one long task (a retail import), shared by the thread
 * doing the work and the screen showing it. The Android counterpart of the parts of
 * `NSProgress` the iOS modules use: unit counts, an additional description and
 * cooperative cancellation. Thread safe.
 */
class TaskProgress(totalUnits: Long = 1) {
    private val total = AtomicLong(totalUnits)
    private val completed = AtomicLong(0)
    private val cancelHandlers = mutableListOf<() -> Unit>()

    @Volatile
    var description: String? = null

    @Volatile
    var isCancelled: Boolean = false
        private set

    var totalUnits: Long
        get() = total.get()
        set(value) = total.set(value)

    var completedUnits: Long
        get() = completed.get()
        set(value) = completed.set(value)

    /** Adds [units] to [completedUnits]. */
    fun advance(units: Long) {
        completed.addAndGet(units)
    }

    /** [completedUnits] over [totalUnits], 0..1. */
    val fraction: Double
        get() {
            val all = total.get()
            return if (all <= 0) 0.0 else (completed.get().toDouble() / all).coerceIn(0.0, 1.0)
        }

    /** Asks the task to stop; each handler runs once, on the calling thread. */
    @Synchronized
    fun cancel() {
        if (isCancelled) return
        isCancelled = true
        cancelHandlers.forEach { it() }
        cancelHandlers.clear()
    }

    /** Runs [handler] on [cancel], or at once when already cancelled. */
    @Synchronized
    fun onCancel(handler: () -> Unit) {
        if (isCancelled) handler() else cancelHandlers += handler
    }
}
