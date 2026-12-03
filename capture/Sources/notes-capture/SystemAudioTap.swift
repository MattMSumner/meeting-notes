import AVFoundation
import CaptureCore
import CoreAudio

/// Captures everything the Mac plays (except this process) through a Core Audio process
/// tap wrapped in a private aggregate device.
final class SystemAudioTap {
    var format: AVAudioFormat { resources.format }
    private let resources: SystemTapResources<AVAudioFormat>
    private var ioProcID: AudioDeviceIOProcID?
    private let callbackLock = NSLock()
    private var callbackTime: UInt64?

    /// Receipt time, independent of converted samples, gaps or digital silence.
    var lastCallbackHostTime: UInt64? {
        callbackLock.lock()
        defer { callbackLock.unlock() }
        return callbackTime
    }

    init() throws {
        let description = CATapDescription(stereoGlobalTapButExcludeProcesses: ownProcessObject().map { [$0] } ?? [])
        description.uuid = UUID()
        description.muteBehavior = .unmuted
        description.isPrivate = true
        resources = try SystemTapResources(
            createTap: { try check(AudioHardwareCreateProcessTap(description, &$0), "create process tap") },
            readFormat: { tapID in
                var streamDescription = try getProperty(tapID, kAudioTapPropertyFormat, AudioStreamBasicDescription())
                return AVAudioFormat(streamDescription: &streamDescription)
            },
            createAggregate: { aggregateID in
                guard let clock = chooseClockDevice(from: try allDevices(), defaultOutput: try defaultOutputDevice()) else {
                    throw CoreAudioError(operation: "find an output device", status: kAudioHardwareBadDeviceError)
                }
                let aggregate: [String: Any] = [
                    kAudioAggregateDeviceNameKey: "notes-capture",
                    kAudioAggregateDeviceUIDKey: UUID().uuidString,
                    kAudioAggregateDeviceMainSubDeviceKey: clock.uid,
                    kAudioAggregateDeviceIsPrivateKey: true,
                    kAudioAggregateDeviceIsStackedKey: false,
                    // Off: an auto-started global tap stops other apps starting a Bluetooth headset's
                    // mic. Zoom, joining a call after the recording began, retried its AirPods mic
                    // for minutes and hung. AudioDeviceStart in start() runs the tap either way.
                    kAudioAggregateDeviceTapAutoStartKey: false,
                    kAudioAggregateDeviceSubDeviceListKey: [[kAudioSubDeviceUIDKey: clock.uid]],
                    kAudioAggregateDeviceTapListKey: [[
                        kAudioSubTapDriftCompensationKey: true,
                        kAudioSubTapUIDKey: description.uuid.uuidString,
                    ]],
                ]
                try check(AudioHardwareCreateAggregateDevice(aggregate as CFDictionary, &aggregateID), "create aggregate device")
            },
            destroyTap: { AudioHardwareDestroyProcessTap($0) },
            destroyAggregate: { AudioHardwareDestroyAggregateDevice($0) }
        )
    }

    /// Starts delivering buffers. Buffers are only valid during the callback.
    /// The "System Audio Recording" permission prompt, if any, appears here.
    func start(onBuffer: @escaping (AVAudioPCMBuffer, UInt64) -> Void) throws {
        let format = self.format
        // Capture the timing fields without retaining the tap from its own IO proc.
        let lock = callbackLock
        try check(AudioDeviceCreateIOProcIDWithBlock(&ioProcID, resources.aggregateID, DispatchQueue(label: "tap.io")) {
            [weak self] _, input, inputTime, _, _ in
            guard let buffer = AVAudioPCMBuffer(pcmFormat: format, bufferListNoCopy: input, deallocator: nil)
            else { return }
            guard buffer.frameLength > 0 else { return }
            lock.lock()
            self?.callbackTime = mach_absolute_time()
            lock.unlock()
            onBuffer(buffer, inputTime.pointee.mHostTime)
        }, "create IO proc")
        try check(AudioDeviceStart(resources.aggregateID, ioProcID), "start system audio capture")
    }

    func stop() {
        if let ioProcID {
            AudioDeviceStop(resources.aggregateID, ioProcID)
            AudioDeviceDestroyIOProcID(resources.aggregateID, ioProcID)
            self.ioProcID = nil
        }
        resources.close()
    }

    deinit { stop() }
}
