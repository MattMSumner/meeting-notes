import AVFoundation
import CaptureCore
import Foundation

/// Records the mic to me.wav and system audio to them.wav in `directory`, until SIGINT,
/// SIGTERM or SIGHUP, then writes capture.json.
func record(to directory: URL) throws -> Int32 {
    // Handle stop signals before anything else, so a Ctrl-C during a permission prompt or
    // setup still ends cleanly (it's acted on once recording starts, which finishes at once).
    var stopRequested = false
    let stopSources = [SIGINT, SIGTERM, SIGHUP].map { sig in
        signal(sig, SIG_IGN)
        let source = DispatchSource.makeSignalSource(signal: sig, queue: .main)
        source.setEventHandler { stopRequested = true }
        source.resume()
        return source
    }
    defer { stopSources.forEach { $0.cancel() } }

    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    guard Microphone.requestAccess() else {
        warn("microphone access denied. Allow NotesCapture in System Settings > Privacy & Security > Microphone.")
        return 1
    }

    let startedAt = Date()
    let start = mach_absolute_time()
    func elapsedTime() -> Double { HostClock.system.seconds(from: start, to: mach_absolute_time()) }
    func lastTapCallback(_ tap: SystemAudioTap?) -> Double? {
        tap?.lastCallbackHostTime.map { HostClock.system.seconds(from: start, to: $0) }
    }

    // Output device changes (like an idle AirPods mic switching them into call mode)
    // break the tap, so it's rebuilt once they settle. See TapRebuildScheduler.
    var rebuilds = TapRebuildScheduler()
    let monitor = DeviceMonitor { change in
        // Device-list changes are mostly our own rebuilds: not worth logging.
        guard change.affectsOutput else { return }
        let elapsed = elapsedTime()
        warn(String(format: "[%.2fs] %@", elapsed, change.description))
        DispatchQueue.main.async { rebuilds.deviceChanged(at: elapsed) }
    }
    defer { withExtendedLifetime(monitor) {} }

    let mic = Microphone()
    var micStarted = false
    var tap: SystemAudioTap?
    var writers: [String: ChannelWriter] = [:]
    var errors: [String: String] = [:]
    var micRestarts = MicRestartPolicy()
    var activeChannel = "me"
    do {
        // Mic first, so a Bluetooth headset switches into call mode as early as possible.
        // Channel offsets in capture.json absorb the difference in start times.
        let meWriter = try ChannelWriter(url: directory.appendingPathComponent("me.wav"), inputFormat: mic.format)
        writers["me"] = meWriter
        // Restart the mic if its input changes or it stops delivering, at most every few seconds.
        func restartMic(_ why: String) {
            guard micRestarts.beginAttempt(at: Date().timeIntervalSince(startedAt)) else { return }
            do {
                try mic.restart()
                micRestarts.succeeded()
                warn(String(format: "[%.2fs] %@; restarted the mic (now %@)",
                             Date().timeIntervalSince(startedAt), why, describe(mic.format)))
            } catch {
                let message = "\(why) and the mic couldn't be restarted: \(error)"
                micRestarts.failed(message)
                warn("ERROR: \(message)")
            }
        }
        micStarted = true
        try mic.start(
            onBuffer: { buffer, hostTime in meWriter.append(buffer, hostTime: hostTime) },
            onConfigurationChange: { restartMic("mic input changed") }
        )
        micRestarts.started(at: Date().timeIntervalSince(startedAt))

        activeChannel = "them"
        let currentTap = try SystemAudioTap()
        tap = currentTap
        let them = try ChannelWriter(url: directory.appendingPathComponent("them.wav"), inputFormat: currentTap.format)
        writers["them"] = them
        let feedThem: (AVAudioPCMBuffer, UInt64) -> Void = { buffer, hostTime in them.append(buffer, hostTime: hostTime) }
        try currentTap.start(onBuffer: feedThem)
        rebuilds.tapStarted(at: elapsedTime())
        warn("recording to \(directory.path) (mic: \(describe(mic.format)), system: \(describe(currentTap.format)))")

        // Warn once each time system audio goes quiet (exact zeros) for long enough, and say
        // so when it comes back.
        var warning = false
        while !stopRequested {
            RunLoop.main.run(until: Date().addingTimeInterval(0.25))
            if stopRequested { break }
            if meWriter.error != nil || them.error != nil { break }
            let elapsed = elapsedTime()
            if mic.secondsSinceLastBuffer >= micStallSeconds {
                restartMic(String(format: "no mic audio for %.0fs", mic.secondsSinceLastBuffer))
            }
            let silence = them.silenceSoFar
            let zeroSeconds = Double(silence.trailingZeroCount) / outputSampleRate
            if let reason = rebuilds.rebuildReason(
                at: elapsed, trailingZeroSeconds: zeroSeconds, lastCallbackAt: lastTapCallback(tap)
            ) {
                if let error = rebuilds.replaceTap(
                    &tap, now: elapsedTime, makeTap: { try SystemAudioTap() },
                    start: { try $0.start(onBuffer: feedThem) }, stop: { $0.stop() }
                ) {
                    warn("ERROR: \(error)")
                } else if reason == .deviceChange {
                    warn(String(format: "[%.2fs] rebuilt system audio capture after device changes", elapsed))
                }
            }
            let blocked = shouldWarnAboutSystemAudio(
                elapsed: elapsed, detector: silence, sampleRate: outputSampleRate)
            if blocked && !warning {
                warn("""
                    WARNING: system audio has been digital silence for \(Int(systemAudioWarningDelay))s \
                    (at \(Int(elapsed))s). Fine if nothing is playing, but if a call is, macOS is \
                    blocking capture: check for a NotesCapture permission prompt.
                    """)
            } else if !blocked && warning {
                warn("system audio is back (at \(Int(elapsed))s)")
            }
            warning = blocked
        }

    } catch {
        errors[activeChannel] = "couldn't start capture: \(error)"
    }

    rebuilds.stopTap(tap, at: elapsedTime(), lastCallbackAt: lastTapCallback(tap), stop: { $0.stop() })
    if micStarted { mic.stop() }
    if let error = micRestarts.pendingError { errors["me"] = error }
    if let error = rebuilds.pendingError { errors["them"] = errors["them"] ?? error }
    let manifest = try CaptureManifest.finish(
        writers: writers, errors: errors, startedAt: startedAt, recordingStart: start, to: directory)
    for (name, channel) in manifest.channels.sorted(by: { $0.key < $1.key }) {
        let offset = channel.offsetSeconds.map { String(format: "starts at %.3fs", $0) } ?? "no audio"
        let silent = channel.allZero ? ", ALL ZEROS" : ""
        warn(String(format: "%@: %.1fs, %@%@", name, channel.durationSeconds, offset, silent))
        if let error = channel.error { warn("ERROR: \(name): \(error)") }
    }
    return manifest.hasErrors ? 1 : 0
}

private func describe(_ format: AVAudioFormat) -> String {
    "\(Int(format.sampleRate / 1000)) kHz \(format.channelCount == 1 ? "mono" : "\(format.channelCount) ch")"
}

/// How long without mic buffers counts as stalled.
private let micStallSeconds: TimeInterval = 3
