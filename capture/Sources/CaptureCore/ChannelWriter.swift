import AVFoundation

/// The format every channel is stored in: what the transcription model wants.
public let outputSampleRate: Double = 16_000

/// What a channel recorded, for capture.json.
public struct ChannelStats: Sendable {
    /// Host time of the first sample, or nil if no audio arrived.
    public let firstHostTime: UInt64?
    public let silence: SilenceDetector
    public let framesWritten: Int
    public let error: String?

    public init(firstHostTime: UInt64?, silence: SilenceDetector, framesWritten: Int, error: String? = nil) {
        self.firstHostTime = firstHostTime
        self.silence = silence
        self.framesWritten = framesWritten
        self.error = error
    }
}

public enum ChannelWriterError: Error {
    case unsupportedFormat(AVAudioFormat)
}

// These seams let unit tests fail I/O and conversion without devices or a full disk.
protocol ChannelSink {
    func write(from buffer: AVAudioPCMBuffer) throws
    func close()
}

extension AVAudioFile: ChannelSink {}

protocol ChannelConverter {
    var inputFormat: AVAudioFormat { get }
    func convert(
        to buffer: AVAudioPCMBuffer, error: NSErrorPointer, withInputFrom block: @escaping AVAudioConverterInputBlock
    ) -> AVAudioConverterOutputStatus
}

extension AVAudioConverter: ChannelConverter {
    func convert(
        to buffer: AVAudioPCMBuffer, error: NSErrorPointer, withInputFrom block: @escaping AVAudioConverterInputBlock
    ) -> AVAudioConverterOutputStatus {
        convert(to: buffer as AVAudioBuffer, error: error, withInputFrom: block)
    }
}

/// Writes one channel to a 16 kHz mono 16-bit WAV, converting from whatever format the
/// device delivers (24 kHz mono from a Bluetooth mic, 48 kHz stereo from the tap).
///
/// Audio is placed by its host timestamp: if a buffer arrives later than the audio so far
/// accounts for (for example while the tap is rebuilt after a device change), the gap is
/// filled with silence, so later speech stays at the right time in the transcript.
///
/// `append` is called from audio threads: it only copies the buffer and hands it to a
/// serial queue, which does the conversion and file I/O.
public final class ChannelWriter: @unchecked Sendable {
    /// Gaps shorter than this are timing jitter, not missing audio.
    public static let gapThreshold: Double = 0.1

    private let queue: DispatchQueue
    private let file: any ChannelSink
    private var converter: any ChannelConverter
    private let makeConverter: (AVAudioFormat, AVAudioFormat) -> (any ChannelConverter)?
    private let outputFormat: AVAudioFormat
    private let clock: HostClock
    private var firstHostTime: UInt64?
    /// Seconds of audio handed to the converter since the first buffer, plus filled gaps.
    /// (Frames written lag behind this: the converter holds some audio back.)
    private var timelineSeconds = 0.0
    private var silence = SilenceDetector()
    private var framesWritten = 0
    private var finished = false
    private var failure: String?

    public convenience init(url: URL, inputFormat: AVAudioFormat, clock: HostClock = .system) throws {
        let settings: [String: Any] = [
            AVFormatIDKey: kAudioFormatLinearPCM,
            AVSampleRateKey: outputSampleRate,
            AVNumberOfChannelsKey: 1,
            AVLinearPCMBitDepthKey: 16,
            AVLinearPCMIsFloatKey: false,
            AVLinearPCMIsBigEndianKey: false,
        ]
        let file = try AVAudioFile(
            forWriting: url, settings: settings, commonFormat: .pcmFormatFloat32, interleaved: false)
        try self.init(file: file, inputFormat: inputFormat, clock: clock)
    }

    init(
        file: any ChannelSink, inputFormat: AVAudioFormat, clock: HostClock = .system,
        makeConverter: @escaping (AVAudioFormat, AVAudioFormat) -> (any ChannelConverter)? = ChannelWriter.makeConverter
    ) throws {
        guard let output = AVAudioFormat(
            commonFormat: .pcmFormatFloat32, sampleRate: outputSampleRate, channels: 1, interleaved: false),
            let converter = makeConverter(inputFormat, output)
        else {
            file.close()
            throw ChannelWriterError.unsupportedFormat(inputFormat)
        }
        self.file = file
        self.converter = converter
        self.makeConverter = makeConverter
        self.outputFormat = output
        self.clock = clock
        self.queue = DispatchQueue(label: "ChannelWriter")
    }

    public func append(_ buffer: AVAudioPCMBuffer, hostTime: UInt64) {
        guard let copy = buffer.deepCopy() else {
            queue.async { [self] in latch("couldn't copy audio buffer") }
            return
        }
        queue.async { [self] in
            guard !finished, failure == nil else { return }
            if firstHostTime == nil { firstHostTime = hostTime }
            fillGap(before: hostTime)
            guard failure == nil else { return }
            if copy.format != converter.inputFormat {
                // A rebuilt device can come back in a different format.
                convertAndWrite(nil)
                guard failure == nil else { return }
                guard let next = makeConverter(copy.format, outputFormat) else {
                    latch("couldn't convert changed audio format: \(copy.format)")
                    return
                }
                converter = next
            }
            convertAndWrite(copy)
            if failure == nil { timelineSeconds += Double(copy.frameLength) / copy.format.sampleRate }
        }
    }

    /// Silence statistics so far, for live warnings while recording.
    public var silenceSoFar: SilenceDetector { queue.sync { silence } }

    /// The first terminal failure. All health state is confined to the writer queue.
    public var error: String? { queue.sync { failure } }

    /// Marks unresolved capture loss; transient retries must not call this.
    public func fail(_ message: String) { queue.sync { latch(message) } }

    /// Drains the converter, closes the file, and returns what was recorded.
    public func finish() -> ChannelStats {
        queue.sync {
            if !finished {
                convertAndWrite(nil)
                file.close()
                finished = true
            }
            return ChannelStats(
                firstHostTime: firstHostTime, silence: silence, framesWritten: framesWritten, error: failure)
        }
    }

    private static func makeConverter(from input: AVAudioFormat, to output: AVAudioFormat) -> (any ChannelConverter)? {
        let converter = AVAudioConverter(from: input, to: output)
        converter?.downmix = true  // without this, stereo -> mono keeps only the left channel
        return converter
    }

    private func latch(_ message: String) {
        guard !finished, failure == nil else { return }
        failure = message
    }

    /// Writes silence up to where audio starting at `hostTime` belongs, if it's late.
    private func fillGap(before hostTime: UInt64) {
        guard let firstHostTime else { return }
        let due = clock.seconds(from: firstHostTime, to: hostTime)
        guard due - timelineSeconds >= Self.gapThreshold else { return }
        // Flush the audio the converter is holding so it lands before the silence.
        let format = converter.inputFormat
        convertAndWrite(nil)
        guard failure == nil else { return }
        guard let fresh = makeConverter(format, outputFormat) else {
            latch("couldn't restart audio converter after a gap")
            return
        }
        converter = fresh
        timelineSeconds = due

        let missing = Int((due * outputSampleRate).rounded()) - framesWritten
        guard missing > 0 else { return }
        guard let zeros = AVAudioPCMBuffer(pcmFormat: outputFormat, frameCapacity: AVAudioFrameCount(missing)) else {
            latch("couldn't allocate silence buffer")
            return
        }
        zeros.frameLength = AVAudioFrameCount(missing)
        memset(zeros.floatChannelData![0], 0, missing * MemoryLayout<Float>.size)
        write(zeros)
    }

    private func write(_ buffer: AVAudioPCMBuffer) {
        guard failure == nil, buffer.frameLength > 0 else { return }
        guard let samples = buffer.floatChannelData?[0] else {
            latch("converted audio has no samples")
            return
        }
        do {
            try file.write(from: buffer)
        } catch {
            latch("couldn't write audio: \(error)")
            return
        }
        silence.add(UnsafeBufferPointer(start: samples, count: Int(buffer.frameLength)))
        framesWritten += Int(buffer.frameLength)
    }

    /// Converts one input buffer, or drains the converter when `input` is nil.
    private func convertAndWrite(_ input: AVAudioPCMBuffer?) {
        guard failure == nil else { return }
        let ratio = outputSampleRate / converter.inputFormat.sampleRate
        let inputFrames = Double(input?.frameLength ?? 0)
        let capacity = AVAudioFrameCount((inputFrames * ratio).rounded(.up)) + 1024
        var supplied = false

        while true {
            guard let out = AVAudioPCMBuffer(pcmFormat: outputFormat, frameCapacity: capacity) else {
                latch("couldn't allocate conversion buffer")
                return
            }
            var error: NSError?
            let status = converter.convert(to: out, error: &error) { _, inputStatus in
                if supplied || input == nil {
                    inputStatus.pointee = input == nil ? .endOfStream : .noDataNow
                    return nil
                }
                supplied = true
                inputStatus.pointee = .haveData
                return input
            }
            if status == .error || error != nil {
                latch("couldn't convert audio: \(error?.localizedDescription ?? "converter returned an error")")
                return
            }
            write(out)
            // Keep pulling only while the converter fills whole buffers.
            if failure != nil || status != .haveData || out.frameLength < out.frameCapacity { return }
        }
    }
}

extension AVAudioPCMBuffer {
    /// A copy that owns its memory. Buffers from Core Audio callbacks are only valid
    /// during the callback.
    func deepCopy() -> AVAudioPCMBuffer? {
        guard let copy = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: frameLength) else { return nil }
        copy.frameLength = frameLength
        let source = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: audioBufferList))
        let destination = UnsafeMutableAudioBufferListPointer(copy.mutableAudioBufferList)
        for (src, dst) in zip(source, destination) {
            guard let from = src.mData, let to = dst.mData else { continue }
            memcpy(to, from, Int(min(src.mDataByteSize, dst.mDataByteSize)))
        }
        return copy
    }
}
