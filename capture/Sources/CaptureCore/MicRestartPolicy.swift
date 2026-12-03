/// Keeps mic restarts recoverable while retaining unresolved loss for the final manifest.
/// Used on the main queue, independently of terminal ChannelWriter failures.
public struct MicRestartPolicy: Sendable {
    public static let minimumInterval: Double = 3

    private var lastAttempt: Double?
    public private(set) var pendingError: String?

    public init() {}

    /// The initial successful mic start also begins the restart interval.
    public mutating func started(at time: Double) {
        lastAttempt = time
        pendingError = nil
    }

    public mutating func beginAttempt(at time: Double) -> Bool {
        if let lastAttempt, time - lastAttempt < Self.minimumInterval { return false }
        lastAttempt = time
        return true
    }

    public mutating func succeeded() { pendingError = nil }

    public mutating func failed(_ message: String) {
        if pendingError == nil { pendingError = message }
    }
}
