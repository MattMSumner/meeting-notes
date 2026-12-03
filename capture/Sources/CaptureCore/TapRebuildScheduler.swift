/// Decides when to rebuild the system audio tap.
///
/// Opening an idle Bluetooth headset's mic switches it into call mode. The switch takes a
/// few seconds (playback sounds garbled meanwhile), and a tap created before it finishes
/// stops receiving audio, delivering exact zeros while playback carries on. Not every step
/// of the switch is visible as a device change, so there are two triggers:
///
/// - Output device changes: rebuild once changes stop for `settleSeconds`.
/// - Exact zeros for `silentSeconds`: rebuild. A tap created after the switch works. If
///   nothing is playing (a paused video, an in-person meeting), the rebuild is harmless,
///   but repeating it every few seconds for an hour is churn, so the wait between silence
///   rebuilds doubles from `minimumInterval` up to `maximumInterval`. It resets when audio
///   flows again or a device changes.
/// - Failed replacements or missing callbacks: retry independently of sample counters.
///   Starting a replacement is not recovery until its callbacks arrive.
public struct TapRebuildScheduler: Sendable {
    public static let settleSeconds: Double = 1.5
    public static let silentSeconds: Double = 1
    public static let minimumInterval: Double = 3
    public static let maximumInterval: Double = 60
    public static let callbackStallSeconds: Double = 3
    // Taps can deliver nothing until playback begins. Allow a longer first-start grace.
    public static let initialCallbackGrace: Double = 10

    public enum Reason: Equatable, Sendable {
        case deviceChange
        case silence
        case recovery
    }

    private var lastChange: Double?
    private var lastRebuild: Double
    private var silenceInterval = minimumInterval
    private var recoveryInterval = minimumInterval
    private var tapStartedAt: Double
    private var receivedCallback = false
    private var failed = false
    public private(set) var pendingError: String?

    /// `startedAt` is when the current tap was created, in seconds into the recording.
    public init(startedAt: Double = 0) {
        lastRebuild = startedAt
        tapStartedAt = startedAt
    }

    /// A start succeeds before Core Audio has necessarily delivered any buffers.
    public mutating func tapStarted(at time: Double) {
        tapStartedAt = time
        lastRebuild = time
        failed = false
    }

    /// `lastCallbackAt` must belong to the current tap, never a stopped predecessor.
    /// Also called at Stop, without scheduling another rebuild.
    public mutating func observeCallbacks(at time: Double, lastCallbackAt: Double?) {
        guard !failed else { return }
        if let lastCallbackAt {
            receivedCallback = true
            if time - lastCallbackAt < Self.callbackStallSeconds {
                pendingError = nil
                recoveryInterval = Self.minimumInterval
                return
            }
        } else {
            let grace = receivedCallback || pendingError != nil
                ? Self.callbackStallSeconds : Self.initialCallbackGrace
            guard time - tapStartedAt >= grace else { return }
        }
        if pendingError == nil { pendingError = "system audio capture stopped delivering callbacks" }
    }

    /// One attempt only: waiting for the next retry belongs to the recording run loop.
    /// Keeping this caller path here lets tests replace tap construction/start/stop with fakes.
    public mutating func replaceTap<T>(
        _ tap: inout T?, now: () -> Double, makeTap: () throws -> T,
        start: (T) throws -> Void, stop: (T) -> Void
    ) -> String? {
        if let old = tap { stop(old) }
        tap = nil
        do {
            let replacement = try makeTap()
            tap = replacement
            try start(replacement)
            // Native setup can take seconds. Callback grace starts only when it completes.
            tapStarted(at: now())
            return nil
        } catch {
            if let replacement = tap { stop(replacement) }
            tap = nil
            failed = true
            lastRebuild = now()  // Backoff also excludes time spent failing and cleaning up.
            let message = "couldn't rebuild system audio capture: \(error)"
            if pendingError == nil { pendingError = message }
            return message
        }
    }

    /// Deliberate teardown can take seconds without callbacks. Freeze health at Stop.
    public mutating func stopTap<T>(
        _ tap: T?, at time: Double, lastCallbackAt: Double?, stop: (T) -> Void
    ) {
        observeCallbacks(at: time, lastCallbackAt: lastCallbackAt)
        if let tap { stop(tap) }
    }

    /// Records an output device change, `time` seconds into the recording.
    public mutating func deviceChanged(at time: Double) {
        lastChange = time
    }

    /// Whether to attempt one rebuild now. The caller must report its outcome via replaceTap.
    public mutating func rebuildReason(
        at time: Double, trailingZeroSeconds: Double, lastCallbackAt: Double?
    ) -> Reason? {
        observeCallbacks(at: time, lastCallbackAt: lastCallbackAt)
        if let lastChange {
            guard time - lastChange >= Self.settleSeconds else { return nil }
            // Device events must not turn repeated failures into a tight retry loop.
            if pendingError != nil, time - lastRebuild < recoveryInterval { return nil }
            self.lastChange = nil
            lastRebuild = time
            silenceInterval = Self.minimumInterval
            if pendingError != nil { backOffRecovery() }
            return .deviceChange
        }
        if pendingError != nil {
            guard time - lastRebuild >= recoveryInterval else { return nil }
            lastRebuild = time
            backOffRecovery()
            return .recovery
        }
        guard lastCallbackAt != nil else { return nil }
        guard trailingZeroSeconds >= Self.silentSeconds else {
            silenceInterval = Self.minimumInterval  // audio is flowing
            return nil
        }
        guard time - lastRebuild >= silenceInterval else { return nil }
        lastRebuild = time
        silenceInterval = min(silenceInterval * 2, Self.maximumInterval)
        return .silence
    }

    private mutating func backOffRecovery() {
        recoveryInterval = min(recoveryInterval * 2, Self.maximumInterval)
    }
}
