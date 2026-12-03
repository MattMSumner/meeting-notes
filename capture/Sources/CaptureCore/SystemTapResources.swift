/// Owns process-tap and aggregate IDs, including before native initialization completes.
/// Injected operations exercise acquisition failures without Core Audio or devices.
public final class SystemTapResources<Format> {
    public enum SetupError: Error, CustomStringConvertible {
        case invalidFormat
        public var description: String { "read tap format failed (invalid format)" }
    }

    public let format: Format
    public private(set) var tapID: UInt32
    public private(set) var aggregateID: UInt32
    private let destroyTap: (UInt32) -> Void
    private let destroyAggregate: (UInt32) -> Void

    public init(
        createTap: (inout UInt32) throws -> Void, readFormat: (UInt32) throws -> Format?,
        createAggregate: (inout UInt32) throws -> Void,
        destroyTap: @escaping (UInt32) -> Void, destroyAggregate: @escaping (UInt32) -> Void
    ) throws {
        var tapID: UInt32 = 0
        var aggregateID: UInt32 = 0
        var transferred = false
        // Swift skips deinit if a stored property is still uninitialized when init throws.
        // The local IDs also cover native calls that set an out parameter before failing.
        defer {
            if !transferred {
                if aggregateID != 0 { destroyAggregate(aggregateID) }
                if tapID != 0 { destroyTap(tapID) }
            }
        }
        try createTap(&tapID)
        guard let format = try readFormat(tapID) else { throw SetupError.invalidFormat }
        try createAggregate(&aggregateID)
        self.format = format
        self.tapID = tapID
        self.aggregateID = aggregateID
        self.destroyTap = destroyTap
        self.destroyAggregate = destroyAggregate
        transferred = true
    }

    public func close() {
        if aggregateID != 0 {
            let id = aggregateID
            aggregateID = 0
            destroyAggregate(id)
        }
        if tapID != 0 {
            let id = tapID
            tapID = 0
            destroyTap(id)
        }
    }

    deinit { close() }
}
