import Foundation
import Testing

@testable import CaptureCore

private typealias Reason = TapRebuildScheduler.Reason

/// Asks the scheduler at each (time, trailing zero seconds) in turn, returning when it
/// said to rebuild and why.
private func rebuilds(
    _ scheduler: inout TapRebuildScheduler, asking checks: [(Double, Double)]
) -> [(Double, Reason)] {
    checks.compactMap { time, zeros in
        scheduler.rebuildReason(at: time, trailingZeroSeconds: zeros, lastCallbackAt: time).map { (time, $0) }
    }
}

private func times(_ result: [(Double, Reason)]) -> [Double] { result.map(\.0) }
private func reasons(_ result: [(Double, Reason)]) -> [Reason] { result.map(\.1) }

@Test func noRebuildWhileAudioFlowsAndDevicesAreStable() {
    var scheduler = TapRebuildScheduler()
    #expect(rebuilds(&scheduler, asking: [(1, 0), (10, 0), (100, 0.5)]).isEmpty)
}

@Test func rebuildsOnceAfterDeviceChangesSettle() {
    // An idle AirPods mic opening: changes at 0.06-0.15 s.
    var scheduler = TapRebuildScheduler()
    scheduler.deviceChanged(at: 0.06)
    scheduler.deviceChanged(at: 0.12)
    let result = rebuilds(&scheduler, asking: [(1.0, 0), (1.62, 0), (1.9, 0), (10, 0)])
    #expect(times(result) == [1.62])
    #expect(reasons(result) == [.deviceChange])
}

@Test func furtherChangesRestartTheWait() {
    var scheduler = TapRebuildScheduler()
    scheduler.deviceChanged(at: 0)
    #expect(rebuilds(&scheduler, asking: [(1.4, 0)]).isEmpty)
    scheduler.deviceChanged(at: 1.4)
    #expect(times(rebuilds(&scheduler, asking: [(2.0, 0), (2.9, 0), (3.5, 0)])) == [2.9])
}

@Test func rebuildsWhenTheTapGoesSilent() {
    // What the AirPods switch did: audio until ~4 s, then exact zeros.
    var scheduler = TapRebuildScheduler()
    let result = rebuilds(&scheduler, asking: [(4.5, 0.5), (5.0, 1.0), (5.5, 1.5)])
    #expect(times(result) == [5.0])
    #expect(reasons(result) == [.silence])
}

@Test func silenceRebuildsBackOffWhenNothingPlays() {
    // An in-person meeting: zeros for an hour. Waits of 3, 6, 12, 24, 48, then 60 s.
    var scheduler = TapRebuildScheduler()
    let checks = stride(from: 0.0, through: 3600.0, by: 0.25).map { ($0, $0) }
    let result = times(rebuilds(&scheduler, asking: checks))
    #expect(Array(result.prefix(7)) == [3, 9, 21, 45, 93, 153, 213])
    #expect(result.count < 70)  // not ~1,200
}

@Test func backoffResetsWhenAudioFlows() {
    var scheduler = TapRebuildScheduler()
    #expect(times(rebuilds(&scheduler, asking: [(3, 3), (9, 9)])) == [3, 9])  // next wait: 12 s
    _ = rebuilds(&scheduler, asking: [(10, 0)])  // audio again
    #expect(times(rebuilds(&scheduler, asking: [(12, 1), (13, 2)])) == [12])  // back to 3 s
}

@Test func backoffResetsAfterADeviceChange() {
    var scheduler = TapRebuildScheduler()
    _ = rebuilds(&scheduler, asking: [(3, 3), (9, 9)])  // next silence wait: 12 s
    scheduler.deviceChanged(at: 10)
    #expect(reasons(rebuilds(&scheduler, asking: [(11.5, 11.5)])) == [.deviceChange])
    #expect(times(rebuilds(&scheduler, asking: [(14, 14), (14.5, 14.5)])) == [14.5])
}

@Test func noSilenceRebuildTooSoonAfterCreatingTheTap() {
    var scheduler = TapRebuildScheduler(startedAt: 10)
    #expect(times(rebuilds(&scheduler, asking: [(11, 1), (12.9, 2.9), (13, 3)])) == [13])
}

@Test func aDeviceChangeRebuildAlsoResetsTheSilenceTimer() {
    var scheduler = TapRebuildScheduler()
    scheduler.deviceChanged(at: 0.1)
    let result = rebuilds(&scheduler, asking: [(1.6, 1.6), (2.0, 2.0), (4.7, 4.7)])
    #expect(times(result) == [1.6, 4.7])
    #expect(reasons(result) == [.deviceChange, .silence])
}

private final class FakeTap {
    var lastCallbackAt: Double?
    let failsToStart: Bool
    var starts = 0
    var stops = 0

    init(lastCallbackAt: Double? = nil, failsToStart: Bool = false) {
        self.lastCallbackAt = lastCallbackAt
        self.failsToStart = failsToStart
    }

    func start() throws {
        starts += 1
        if failsToStart { throw NSError(domain: "SyntheticTapStart", code: 1) }
    }

    func stop() { stops += 1 }
}

/// Drives the same replacement path as Record with a fake clock and tap factory.
private final class TapRig {
    enum Outcome { case constructionFailure, startFailure, started }
    var time = 0.0
    var scheduler = TapRebuildScheduler()
    var tap: FakeTap? = FakeTap(lastCallbackAt: 0)
    var outcomes: [Outcome] = []
    var attempts: [Double] = []
    var created: [FakeTap] = []
    var failures: [String] = []
    var factorySeconds = 0.0
    var startSeconds = 0.0
    var stopSeconds = 0.0

    @discardableResult
    func poll(at time: Double, zeros: Double = 0) -> Reason? {
        self.time = time
        guard let reason = scheduler.rebuildReason(
            at: time, trailingZeroSeconds: zeros, lastCallbackAt: tap?.lastCallbackAt
        ) else { return nil }
        let error = scheduler.replaceTap(&tap, now: { self.time }, makeTap: {
            self.attempts.append(self.time)
            self.time += self.factorySeconds
            let outcome = self.outcomes.isEmpty ? .started : self.outcomes.removeFirst()
            if outcome == .constructionFailure { throw NSError(domain: "SyntheticTapConstruction", code: 1) }
            let tap = FakeTap(failsToStart: outcome == .startFailure)
            self.created.append(tap)
            return tap
        }, start: {
            self.time += self.startSeconds
            try $0.start()
        }, stop: {
            $0.stop()
            self.time += self.stopSeconds
        })
        if let error { failures.append(error) }
        return reason
    }

    func finish(at time: Double) {
        self.time = time
        scheduler.stopTap(tap, at: time, lastCallbackAt: tap?.lastCallbackAt, stop: {
            $0.stop()
            self.time += self.stopSeconds
        })
    }
}

@Test(arguments: [TapRig.Outcome.constructionFailure, .startFailure])
private func failedDeviceReplacementRetriesWithFrozenCountersThenRecovers(outcome: TapRig.Outcome) {
    let rig = TapRig()
    let original = rig.tap!
    rig.outcomes = [outcome, .started]
    rig.scheduler.deviceChanged(at: 0)
    #expect(rig.poll(at: 1.5) == .deviceChange)
    #expect(original.stops == 1)
    #expect(rig.tap == nil)
    #expect(rig.scheduler.pendingError != nil)
    if outcome == .startFailure {
        #expect(rig.created[0].starts == 1)
        #expect(rig.created[0].stops == 1)
    }
    // The writer's trailing-zero count is frozen below the silence threshold forever.
    for time in stride(from: 1.75, to: 4.5, by: 0.25) {
        #expect(rig.poll(at: time, zeros: 0.25) == nil)
    }
    #expect(rig.poll(at: 4.5, zeros: 0.25) == .recovery)
    #expect(rig.attempts == [1.5, 4.5])
    #expect(rig.scheduler.pendingError != nil)  // start is not callback recovery
    rig.tap?.lastCallbackAt = 4.75
    #expect(rig.poll(at: 4.75) == nil)
    #expect(rig.scheduler.pendingError == nil)
    // The recovered tap's zeros use the ordinary silence policy again.
    rig.tap?.lastCallbackAt = 7.5
    #expect(rig.poll(at: 7.5, zeros: 2) == .silence)
}

@Test func successfulReplacementWithoutCallbacksKeepsTheOutageAndBacksOff() {
    let rig = TapRig()
    rig.outcomes = [.constructionFailure, .started, .started]
    rig.scheduler.deviceChanged(at: 0)
    _ = rig.poll(at: 1.5)
    let error = rig.scheduler.pendingError
    _ = rig.poll(at: 4.5)
    #expect(rig.tap != nil)
    #expect(rig.scheduler.pendingError == error)
    for time in stride(from: 4.75, to: 10.5, by: 0.25) {
        #expect(rig.poll(at: time) == nil)
    }
    let stalled = rig.tap!
    #expect(rig.poll(at: 10.5) == .recovery)
    #expect(stalled.stops == 1)
    // A predecessor's callback cannot recover the current tap.
    stalled.lastCallbackAt = 10.75
    #expect(rig.poll(at: 10.75) == nil)
    #expect(rig.scheduler.pendingError == error)
    rig.tap?.lastCallbackAt = 11
    #expect(rig.poll(at: 11) == nil)
    #expect(rig.scheduler.pendingError == nil)
}

@Test(arguments: [0.0, 0.25, 20.0])
private func repeatedFailuresStayBoundedRegardlessOfFrozenSilence(zeros: Double) {
    let rig = TapRig()
    rig.outcomes = Array(repeating: .constructionFailure, count: 100)
    rig.scheduler.deviceChanged(at: 0)
    for time in stride(from: 0.0, through: 3600, by: 0.25) { _ = rig.poll(at: time, zeros: zeros) }
    #expect(Array(rig.attempts.prefix(8)) == [1.5, 4.5, 10.5, 22.5, 46.5, 94.5, 154.5, 214.5])
    #expect(rig.attempts.count < 70)
    #expect(zip(rig.attempts.dropFirst(), rig.attempts).allSatisfy { $0 - $1 <= 60 })
    #expect(rig.failures.count == rig.attempts.count)
    #expect(rig.scheduler.pendingError == rig.failures.first)
    let attempts = rig.attempts
    rig.finish(at: 3600.25)
    #expect(rig.attempts == attempts)  // Stop finalizes immediately, without waiting for retry.
    #expect(rig.scheduler.pendingError != nil)
}

@Test func deviceEventsDuringAnOutageStillSettleAndRespectBackoff() {
    let rig = TapRig()
    rig.outcomes = [.startFailure, .constructionFailure, .started]
    rig.scheduler.deviceChanged(at: 0)
    _ = rig.poll(at: 1.5)
    rig.scheduler.deviceChanged(at: 1.75)
    #expect(rig.poll(at: 3.25) == nil)
    #expect(rig.poll(at: 4.5) == .deviceChange)
    rig.scheduler.deviceChanged(at: 4.75)
    #expect(rig.poll(at: 6.25) == nil)
    rig.scheduler.deviceChanged(at: 10)
    #expect(rig.poll(at: 10.5) == nil)
    #expect(rig.poll(at: 11.5) == .deviceChange)
    #expect(rig.attempts == [1.5, 4.5, 11.5])
}

@Test func missingInitialCallbacksHaveGraceThenRetryWithoutSampleCounters() {
    let rig = TapRig()
    rig.tap?.lastCallbackAt = nil
    for time in stride(from: 0.0, to: 10, by: 0.25) { #expect(rig.poll(at: time) == nil) }
    #expect(rig.scheduler.pendingError == nil)
    #expect(rig.poll(at: 10) == .recovery)
    #expect(rig.scheduler.pendingError != nil)
    #expect(rig.poll(at: 15.75) == nil)
    #expect(rig.poll(at: 16) == .recovery)
    rig.finish(at: 16.25)
    #expect(rig.scheduler.pendingError != nil)
}

@Test func callbacksCanBeginDuringInitialGraceWithoutARebuild() {
    let rig = TapRig()
    rig.tap?.lastCallbackAt = nil
    #expect(rig.poll(at: 7) == nil)
    rig.tap?.lastCallbackAt = 7.25
    #expect(rig.poll(at: 7.25) == nil)
    #expect(rig.scheduler.pendingError == nil)
    #expect(rig.attempts.isEmpty)
    // After callbacks have begun, a frozen nonzero counter cannot hide a stall.
    #expect(rig.poll(at: 10.25) == .recovery)
    #expect(rig.scheduler.pendingError != nil)
}

@Test func stopDetectsStalledCallbacksWithoutStartingAnotherTap() {
    let rig = TapRig()
    rig.finish(at: 3)
    #expect(rig.attempts.isEmpty)
    #expect(rig.scheduler.pendingError != nil)
    #expect(rig.tap?.stops == 1)
}

@Test func currentCallbacksClearLossAtStop() {
    let rig = TapRig()
    #expect(rig.poll(at: 3) == .recovery)
    rig.tap?.lastCallbackAt = 3.25
    rig.finish(at: 3.5)
    #expect(rig.scheduler.pendingError == nil)
    #expect(rig.attempts == [3])
}

@Test(arguments: [false, true])
private func replacementCallbackGraceStartsAfterSlowSetupCompletes(slowStart: Bool) {
    let rig = TapRig()
    rig.factorySeconds = slowStart ? 0 : 4
    rig.startSeconds = slowStart ? 4 : 0
    rig.scheduler.deviceChanged(at: 0)
    #expect(rig.poll(at: 1.5) == .deviceChange)
    #expect(rig.time == 5.5)
    #expect(rig.poll(at: 5.5) == nil)
    #expect(rig.scheduler.pendingError == nil)
    #expect(rig.poll(at: 8.499) == nil)
    #expect(rig.poll(at: 8.5) == .recovery)
    #expect(rig.scheduler.pendingError != nil)
}

@Test(arguments: [TapRig.Outcome.constructionFailure, .startFailure])
private func failedAttemptBackoffStartsAfterSlowFailureAndCleanup(outcome: TapRig.Outcome) {
    let rig = TapRig()
    rig.outcomes = [outcome, .started]
    rig.factorySeconds = 4
    rig.startSeconds = 4
    rig.stopSeconds = 4
    rig.scheduler.deviceChanged(at: 0)
    #expect(rig.poll(at: 1.5) == .deviceChange)
    let completed = rig.time
    let attempts = rig.attempts
    #expect(rig.poll(at: completed) == nil)
    #expect(rig.poll(at: completed + 2.999) == nil)
    #expect(rig.attempts == attempts)
    #expect(rig.poll(at: completed + 3) == .recovery)
    let restarted = rig.time
    #expect(rig.scheduler.pendingError != nil)
    #expect(rig.poll(at: restarted) == nil)
    #expect(rig.poll(at: restarted + 5.999) == nil)
    rig.tap?.lastCallbackAt = restarted + 6
    #expect(rig.poll(at: restarted + 6) == nil)
    #expect(rig.scheduler.pendingError == nil)
}

@Test(arguments: [false, true])
private func finalTapHealthUsesStopBoundaryBeforeSlowTeardown(stalled: Bool) {
    let rig = TapRig()
    rig.tap?.lastCallbackAt = 20
    rig.stopSeconds = 4
    let boundary = stalled ? 23.0 : 20.5
    rig.finish(at: boundary)
    #expect(rig.time == boundary + 4)
    #expect((rig.scheduler.pendingError != nil) == stalled)
    #expect(rig.tap?.stops == 1)
    #expect(rig.attempts.isEmpty)
}
