import AVFoundation
import Foundation
import Testing

@testable import CaptureCore

private let mono = AVAudioFormat(
    commonFormat: .pcmFormatFloat32, sampleRate: outputSampleRate, channels: 1, interleaved: false)!
private let ticks = HostClock(numerator: 1, denominator: 1)

private func audio() -> AVAudioPCMBuffer {
    let buffer = AVAudioPCMBuffer(pcmFormat: mono, frameCapacity: 160)!
    buffer.frameLength = 160
    for i in 0..<160 { buffer.floatChannelData![0][i] = 0.25 }
    return buffer
}

private final class Sink: ChannelSink {
    let writesBeforeFailure: Int
    let file: AVAudioFile?
    var writes = 0
    var closes = 0
    var frames = 0

    init(writesBeforeFailure: Int = .max, url: URL? = nil) throws {
        self.writesBeforeFailure = writesBeforeFailure
        file = try url.map {
            try AVAudioFile(forWriting: $0, settings: mono.settings)
        }
    }

    func write(from buffer: AVAudioPCMBuffer) throws {
        writes += 1
        if writes > writesBeforeFailure {
            throw NSError(domain: "SyntheticSink", code: writes, userInfo: [NSLocalizedDescriptionKey: "write failed"])
        }
        try file?.write(from: buffer)
        frames += Int(buffer.frameLength)
    }

    func close() {
        closes += 1
        file?.close()
    }
}

private final class Converter: ChannelConverter {
    enum Failure { case none, append, statusOnly, errorOnly, drain }
    let inputFormat: AVAudioFormat
    let failure: Failure
    var calls = 0

    init(format: AVAudioFormat = mono, failure: Failure = .none) {
        inputFormat = format
        self.failure = failure
    }

    func convert(
        to buffer: AVAudioPCMBuffer, error: NSErrorPointer, withInputFrom block: @escaping AVAudioConverterInputBlock
    ) -> AVAudioConverterOutputStatus {
        calls += 1
        var status = AVAudioConverterInputStatus.noDataNow
        let input = block(160, &status) as? AVAudioPCMBuffer
        if failure == .append || failure == .statusOnly || failure == .errorOnly || (failure == .drain && input == nil) {
            // Error output is not a successful conversion, even if it has samples.
            buffer.frameLength = 160
            for i in 0..<160 { buffer.floatChannelData![0][i] = 0.5 }
            if failure != .statusOnly {
                error?.pointee = NSError(
                    domain: "SyntheticConverter", code: 1, userInfo: [NSLocalizedDescriptionKey: "conversion failed"])
            }
            return failure == .errorOnly ? .inputRanDry : .error
        }
        guard let input else {
            buffer.frameLength = 0
            return .endOfStream
        }
        buffer.frameLength = input.frameLength
        for i in 0..<Int(input.frameLength) { buffer.floatChannelData![0][i] = input.floatChannelData![0][i] }
        return .inputRanDry
    }
}

@Test(arguments: [0, 1])
func failedWritesDoNotCountSamplesAndPreserveFirstFailure(successes: Int) throws {
    let sink = try Sink(writesBeforeFailure: successes)
    let converter = Converter()
    let writer = try ChannelWriter(file: sink, inputFormat: mono, clock: ticks, makeConverter: { _, _ in converter })
    for i in 0..<4 { writer.append(audio(), hostTime: UInt64(i * 10_000_000)) }
    let first = writer.error
    writer.fail("later failure")
    let stats = writer.finish()
    writer.append(audio(), hostTime: 0)
    writer.fail("after finish")
    let again = writer.finish()

    #expect(first?.contains("write failed") == true)
    #expect(stats.error == first)
    #expect(again.error == first)
    #expect(stats.framesWritten == successes * 160)
    #expect(stats.silence.sampleCount == stats.framesWritten)
    #expect(stats.silence.nonZeroCount == stats.framesWritten)
    #expect(again.framesWritten == stats.framesWritten)
    #expect(sink.writes == successes + 1)
    #expect(sink.closes == 1)
}

@Test(arguments: [Converter.Failure.append, .statusOnly, .errorOnly, .drain])
private func conversionFailuresAreLatchedIncludingDrain(failure: Converter.Failure) throws {
    let sink = try Sink()
    let converter = Converter(failure: failure)
    let writer = try ChannelWriter(file: sink, inputFormat: mono, makeConverter: { _, _ in converter })
    writer.append(audio(), hostTime: 0)
    let stats = writer.finish()

    #expect(stats.error?.contains("couldn't convert audio") == true)
    #expect(stats.framesWritten == (failure == .drain ? 160 : 0))
    #expect(stats.silence.sampleCount == stats.framesWritten)
    #expect(sink.frames == stats.framesWritten)
    #expect(sink.closes == 1)
    #expect(converter.calls == (failure == .drain ? 2 : 1))
}

@Test(arguments: [false, true])
func unsupportedConverterRebuildFailsInsteadOfDroppingAudio(gap: Bool) throws {
    let sink = try Sink()
    var creations = 0
    let writer = try ChannelWriter(file: sink, inputFormat: mono, clock: ticks, makeConverter: { format, _ in
        creations += 1
        return creations == 1 ? Converter(format: format) : nil
    })
    writer.append(audio(), hostTime: 0)
    let changed = AVAudioFormat(
        commonFormat: .pcmFormatFloat32, sampleRate: 24_000, channels: 1, interleaved: false)!
    let next = gap ? audio() : AVAudioPCMBuffer(pcmFormat: changed, frameCapacity: 160)!
    next.frameLength = 160
    writer.append(next, hostTime: gap ? 1_000_000_000 : 10_000_000)
    let stats = writer.finish()

    #expect(stats.error != nil)
    #expect(stats.framesWritten == 160)
    #expect(creations == 2)
    #expect(sink.closes == 1)
}

@Test func failedSilencePaddingDoesNotCountTheGapOrLaterAudio() throws {
    let sink = try Sink(writesBeforeFailure: 1)
    let writer = try ChannelWriter(file: sink, inputFormat: mono, clock: ticks, makeConverter: { format, _ in
        Converter(format: format)
    })
    writer.append(audio(), hostTime: 0)
    writer.append(audio(), hostTime: 1_000_000_000)
    let stats = writer.finish()

    #expect(stats.error?.contains("write failed") == true)
    #expect(stats.framesWritten == 160)
    #expect(stats.silence.sampleCount == 160)
    #expect(stats.silence.trailingZeroCount == 0)
    #expect(sink.writes == 2)
}

@Test func finalizationClosesBothChannelsAndPublishesReadablePartialAudio() throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: directory) }
    let me = try Sink(writesBeforeFailure: 1, url: directory.appendingPathComponent("me.wav"))
    let them = try Sink(url: directory.appendingPathComponent("them.wav"))
    func writer(_ sink: Sink) throws -> ChannelWriter {
        try ChannelWriter(file: sink, inputFormat: mono, clock: ticks, makeConverter: { format, _ in
            Converter(format: format)
        })
    }
    let meWriter = try writer(me)
    let themWriter = try writer(them)
    for i in 0..<3 {
        meWriter.append(audio(), hostTime: UInt64(i * 10_000_000))
        themWriter.append(audio(), hostTime: UInt64(i * 10_000_000))
    }
    let manifest = try CaptureManifest.finish(
        writers: ["me": meWriter, "them": themWriter], startedAt: Date(timeIntervalSince1970: 0),
        recordingStart: 0, to: directory, clock: ticks)

    #expect(manifest.hasErrors)
    #expect(me.closes == 1)
    #expect(them.closes == 1)
    #expect(manifest.channels["me"]?.durationSeconds == 0.01)
    #expect(manifest.channels["them"]?.durationSeconds == 0.03)
    #expect(manifest.channels["me"]?.error?.contains("write failed") == true)
    #expect(manifest.channels["them"]?.error == nil)
    #expect(try CaptureManifest.decode(Data(contentsOf: directory.appendingPathComponent("capture.json"))) == manifest)
    #expect(try AVAudioFile(forReading: directory.appendingPathComponent("me.wav")).length == 160)
    #expect(try AVAudioFile(forReading: directory.appendingPathComponent("them.wav")).length == 480)
}

@Test func terminalFailureIsSafeDuringConcurrentAppendsAndFinishes() throws {
    let sink = try Sink()
    let writer = try ChannelWriter(file: sink, inputFormat: mono, makeConverter: { format, _ in
        Converter(format: format)
    })
    writer.append(audio(), hostTime: 0)
    writer.fail("first failure")
    DispatchQueue.concurrentPerform(iterations: 60) { i in
        switch i % 3 {
        case 0: writer.append(audio(), hostTime: UInt64(i))
        case 1: writer.fail("later failure")
        default: _ = writer.finish()
        }
        #expect(writer.error == "first failure")
    }
    let stats = writer.finish()

    #expect(stats.error == "first failure")
    #expect(stats.framesWritten == 160)
    #expect(sink.frames == 160)
    #expect(sink.closes == 1)
}

@Test func setupFailurePublishesHealthAndClosesTheStartedChannel() throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: directory) }
    let sink = try Sink()
    let writer = try ChannelWriter(file: sink, inputFormat: mono, makeConverter: { format, _ in
        Converter(format: format)
    })
    writer.append(audio(), hostTime: 0)
    let manifest = try CaptureManifest.finish(
        writers: ["me": writer], errors: ["them": "synthetic startup failure"],
        startedAt: Date(timeIntervalSince1970: 0), recordingStart: 0, to: directory)

    #expect(sink.closes == 1)
    #expect(manifest.hasErrors)
    #expect(manifest.channels["me"]?.durationSeconds == 0.01)
    #expect(manifest.channels["them"]?.durationSeconds == 0)
    #expect(manifest.channels["them"]?.offsetSeconds == nil)
    #expect(manifest.channels["them"]?.error == "synthetic startup failure")
    #expect(try CaptureManifest.decode(Data(contentsOf: directory.appendingPathComponent("capture.json"))) == manifest)
}

@Test func manifestPublicationFailureStillClosesBothChannels() throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(
        at: directory.appendingPathComponent("capture.json"), withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: directory) }
    let sinks = try [Sink(), Sink()]
    let writers = try sinks.map { sink in
        try ChannelWriter(file: sink, inputFormat: mono, makeConverter: { format, _ in Converter(format: format) })
    }

    #expect(throws: (any Error).self) {
        try CaptureManifest.finish(
            writers: ["me": writers[0], "them": writers[1]], startedAt: Date(timeIntervalSince1970: 0),
            recordingStart: 0, to: directory)
    }
    #expect(sinks.allSatisfy { $0.closes == 1 })
}

@Test func transientMicRestartFailureRecoversWhileBothWritersContinue() throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: directory) }
    let me = try ChannelWriter(file: Sink(), inputFormat: mono, clock: ticks, makeConverter: { format, _ in
        Converter(format: format)
    })
    let them = try ChannelWriter(file: Sink(), inputFormat: mono, clock: ticks, makeConverter: { format, _ in
        Converter(format: format)
    })
    me.append(audio(), hostTime: 0)
    them.append(audio(), hostTime: 0)
    var policy = MicRestartPolicy()
    policy.started(at: 0)
    var attempts = 0
    func restart(at time: Double) {
        guard policy.beginAttempt(at: time) else { return }
        do {
            attempts += 1
            if attempts == 1 { throw NSError(domain: "SyntheticMic", code: 1) }
            policy.succeeded()
        } catch {
            policy.failed("synthetic restart failure: \(error)")
        }
    }

    restart(at: 3)
    #expect(attempts == 1)
    #expect(policy.pendingError != nil)
    // Record's loop continues because recoverable mic loss is not a writer failure.
    #expect(me.error == nil)
    #expect(them.error == nil)
    them.append(audio(), hostTime: 3_000_000_000)
    restart(at: 5.999)
    #expect(attempts == 1)
    restart(at: 6)
    #expect(attempts == 2)
    #expect(policy.pendingError == nil)
    me.append(audio(), hostTime: 6_000_000_000)
    them.append(audio(), hostTime: 6_000_000_000)
    #expect(me.silenceSoFar.nonZeroCount == 320)
    #expect(them.silenceSoFar.nonZeroCount == 480)
    let errors = policy.pendingError.map { ["me": $0] } ?? [:]
    let manifest = try CaptureManifest.finish(
        writers: ["me": me, "them": them], errors: errors,
        startedAt: Date(timeIntervalSince1970: 0), recordingStart: 0, to: directory, clock: ticks)

    #expect(!manifest.hasErrors)
    #expect(manifest.channels["me"]?.error == nil)
    #expect(manifest.channels["them"]?.error == nil)
    #expect(me.finish().silence.nonZeroCount == 320)
    #expect(them.finish().silence.nonZeroCount == 480)
}

@Test(arguments: [false, true])
func unresolvedMicLossIsReportedAtStopWithoutReplacingAWriterFailure(writeFails: Bool) throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: directory) }
    let meSink = try Sink(writesBeforeFailure: writeFails ? 0 : .max)
    let themSink = try Sink()
    func writer(_ sink: Sink) throws -> ChannelWriter {
        try ChannelWriter(file: sink, inputFormat: mono, makeConverter: { format, _ in Converter(format: format) })
    }
    let me = try writer(meSink)
    let them = try writer(themSink)
    me.append(audio(), hostTime: 0)
    them.append(audio(), hostTime: 0)
    var policy = MicRestartPolicy()
    policy.started(at: 0)
    let attempt1 = policy.beginAttempt(at: 3)
    #expect(attempt1)
    policy.failed("first unresolved mic restart failure")
    let attempt2 = policy.beginAttempt(at: 6)
    #expect(attempt2)
    policy.failed("later unresolved mic restart failure")
    #expect(policy.pendingError == "first unresolved mic restart failure")
    #expect((me.error != nil) == writeFails)
    #expect(them.error == nil)
    them.append(audio(), hostTime: 1)
    let manifest = try CaptureManifest.finish(
        writers: ["me": me, "them": them], errors: ["me": policy.pendingError!],
        startedAt: Date(timeIntervalSince1970: 0), recordingStart: 0, to: directory)

    #expect(manifest.hasErrors)
    if writeFails {
        #expect(manifest.channels["me"]?.error?.contains("write failed") == true)
    } else {
        #expect(manifest.channels["me"]?.error == "first unresolved mic restart failure")
    }
    #expect(manifest.channels["me"]?.durationSeconds == (writeFails ? 0 : 0.01))
    #expect(manifest.channels["them"]?.error == nil)
    #expect(them.finish().silence.nonZeroCount == 320)
    #expect(meSink.closes == 1)
    #expect(themSink.closes == 1)
    #expect(try CaptureManifest.decode(Data(contentsOf: directory.appendingPathComponent("capture.json"))) == manifest)
}

@Test(arguments: [false, true], [false, true])
func tapRecoveryReportsUnresolvedLossAndPreservesWriterErrors(writeFails: Bool, callbacksRecover: Bool) throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: directory) }
    let meSink = try Sink()
    let themSink = try Sink(writesBeforeFailure: writeFails ? 1 : .max)
    func writer(_ sink: Sink) throws -> ChannelWriter {
        try ChannelWriter(file: sink, inputFormat: mono, clock: ticks, makeConverter: { format, _ in
            Converter(format: format)
        })
    }
    let me = try writer(meSink)
    let them = try writer(themSink)
    me.append(audio(), hostTime: 0)
    them.append(audio(), hostTime: 0)
    // A real sink failure is latched before any tap retry. A healthy writer remains usable.
    them.append(audio(), hostTime: 10_000_000)
    let writerError = them.error
    #expect((writerError != nil) == writeFails)
    var policy = TapRebuildScheduler()
    var tap: Int? = 0
    policy.deviceChanged(at: 0)
    #expect(policy.rebuildReason(at: 1.5, trailingZeroSeconds: 0, lastCallbackAt: 0) == .deviceChange)
    let failure = policy.replaceTap(&tap, now: { 1.5 }, makeTap: {
        throw NSError(domain: "SyntheticTap", code: 1)
    }, start: { _ in }, stop: { _ in })
    #expect(failure != nil)
    #expect(policy.pendingError != nil)
    #expect(them.error == writerError)  // Retry failures never poison a healthy writer.
    #expect(policy.rebuildReason(at: 4.5, trailingZeroSeconds: 0, lastCallbackAt: nil) == .recovery)
    #expect(policy.replaceTap(&tap, now: { 4.5 }, makeTap: { 1 }, start: { _ in }, stop: { _ in }) == nil)
    #expect(policy.pendingError != nil)  // Construction/start alone leaves loss unresolved.
    let callback = callbacksRecover ? 4.75 : nil
    policy.observeCallbacks(at: 4.75, lastCallbackAt: callback)
    if callbacksRecover { them.append(audio(), hostTime: 4_750_000_000) }
    me.append(audio(), hostTime: 4_750_000_000)
    let errors = policy.pendingError.map { ["them": $0] } ?? [:]
    let manifest = try CaptureManifest.finish(
        writers: ["me": me, "them": them], errors: errors,
        startedAt: Date(timeIntervalSince1970: 0), recordingStart: 0, to: directory, clock: ticks)

    #expect(manifest.hasErrors == (writeFails || !callbacksRecover))
    #expect(manifest.channels["me"]?.error == nil)
    #expect(me.finish().silence.nonZeroCount == 320)
    if writeFails {
        #expect(manifest.channels["them"]?.error == writerError)
        #expect(writerError?.contains("write failed") == true)
        #expect(them.finish().framesWritten == 160)
    } else {
        #expect(manifest.channels["them"]?.error == policy.pendingError)
        #expect(them.finish().silence.nonZeroCount == (callbacksRecover ? 480 : 320))
        // Resuming keeps host-clock alignment and fills the gap using the existing writer.
        #expect(them.finish().framesWritten == (callbacksRecover ? 76_160 : 320))
    }
    #expect(meSink.closes == 1)
    #expect(themSink.closes == 1)
    #expect(try CaptureManifest.decode(Data(contentsOf: directory.appendingPathComponent("capture.json"))) == manifest)
}
