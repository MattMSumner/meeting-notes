import Foundation

/// capture.json: what `notes-capture record` produced, read by the Python pipeline.
public struct CaptureManifest: Codable, Equatable, Sendable {
    public struct Channel: Codable, Equatable, Sendable {
        public let file: String
        /// Seconds from the start of the recording to this channel's first sample, measured
        /// on the shared host clock. Nil if the channel never received audio.
        public let offsetSeconds: Double?
        public let durationSeconds: Double
        /// True if every sample was zero: for the tap, almost certainly a permission problem.
        public let allZero: Bool
        /// The first terminal failure, with successfully written audio still available.
        public let error: String?

        public init(file: String, offsetSeconds: Double?, durationSeconds: Double, allZero: Bool, error: String? = nil) {
            self.file = file
            self.offsetSeconds = offsetSeconds
            self.durationSeconds = durationSeconds
            self.allZero = allZero
            self.error = error
        }
    }

    public let startedAt: Date
    public let sampleRate: Int
    public let channels: [String: Channel]

    public init(startedAt: Date, sampleRate: Int, channels: [String: Channel]) {
        self.startedAt = startedAt
        self.sampleRate = sampleRate
        self.channels = channels
    }

    public func encoded() throws -> Data {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        encoder.dateEncodingStrategy = .iso8601
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        return try encoder.encode(self)
    }

    public static func decode(_ data: Data) throws -> CaptureManifest {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        decoder.dateDecodingStrategy = .iso8601
        return try decoder.decode(CaptureManifest.self, from: data)
    }

    public var hasErrors: Bool { channels.values.contains { $0.error != nil } }

    /// Closes every writer before publishing completion, including after setup failures.
    public static func finish(
        writers: [String: ChannelWriter], errors: [String: String] = [:],
        startedAt: Date, recordingStart: UInt64, to directory: URL, clock: HostClock = .system
    ) throws -> CaptureManifest {
        var channels: [String: Channel] = [:]
        for name in ["me", "them"] {
            if let error = errors[name] { writers[name]?.fail(error) }
            let stats = writers[name]?.finish() ?? ChannelStats(
                firstHostTime: nil, silence: SilenceDetector(), framesWritten: 0, error: errors[name])
            channels[name] = Channel(file: "\(name).wav", stats: stats, recordingStart: recordingStart, clock: clock)
        }
        let manifest = CaptureManifest(startedAt: startedAt, sampleRate: Int(outputSampleRate), channels: channels)
        try manifest.encoded().write(to: directory.appendingPathComponent("capture.json"), options: .atomic)
        return manifest
    }
}

extension CaptureManifest.Channel {
    public init(file: String, stats: ChannelStats, recordingStart: UInt64, clock: HostClock) {
        self.init(
            file: file,
            offsetSeconds: stats.firstHostTime.map { clock.seconds(from: recordingStart, to: $0) },
            durationSeconds: Double(stats.framesWritten) / outputSampleRate,
            allZero: stats.silence.isAllZero,
            error: stats.error
        )
    }
}
