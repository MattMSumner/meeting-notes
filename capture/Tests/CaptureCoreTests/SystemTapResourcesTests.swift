import Testing

@testable import CaptureCore

private enum SetupFailure: Error, CaseIterable {
    case beforeAcquisition, tapCreation, formatRead, invalidFormat, clockSelection, aggregateCreation
}

private final class TapSetup {
    var live: Set<UInt32> = []
    var destroyed: [UInt32] = []

    func make(failure: SetupFailure? = nil) throws -> SystemTapResources<Int> {
        try SystemTapResources(
            createTap: { id in
                if failure == .beforeAcquisition { throw SetupFailure.beforeAcquisition }
                id = 11
                #expect(self.live.insert(id).inserted)
                if failure == .tapCreation { throw SetupFailure.tapCreation }
            },
            readFormat: { id in
                #expect(id == 11)
                #expect(self.live == [11])
                if failure == .formatRead { throw SetupFailure.formatRead }
                return failure == .invalidFormat ? nil : 48_000
            },
            createAggregate: { id in
                if failure == .clockSelection { throw SetupFailure.clockSelection }
                id = 22
                #expect(self.live.insert(id).inserted)
                if failure == .aggregateCreation { throw SetupFailure.aggregateCreation }
            },
            destroyTap: { self.destroy($0) }, destroyAggregate: { self.destroy($0) }
        )
    }

    private func destroy(_ id: UInt32) {
        #expect(live.remove(id) != nil)
        destroyed.append(id)
    }
}

@Test(arguments: SetupFailure.allCases)
private func partialTapSetupFailuresReleaseEveryAcquiredID(failure: SetupFailure) {
    let setup = TapSetup()
    let released: [UInt32] = switch failure {
    case .beforeAcquisition: []
    case .aggregateCreation: [22, 11]
    default: [11]
    }
    // Repeated factory failures must not accumulate native resources between retries.
    for attempt in 1...3 {
        do {
            _ = try setup.make(failure: failure)
            Issue.record("setup unexpectedly succeeded")
        } catch SystemTapResources<Int>.SetupError.invalidFormat {
            #expect(failure == .invalidFormat)
        } catch {
            #expect(error as? SetupFailure == failure)
        }
        #expect(setup.live.isEmpty)
        #expect(setup.destroyed == Array(repeating: released, count: attempt).flatMap { $0 })
    }
}

@Test(arguments: [false, true])
private func successfulTapSetupRetainsOwnershipAndClosesOnce(explicitClose: Bool) throws {
    let setup = TapSetup()
    var resources: SystemTapResources<Int>? = try setup.make()
    weak var retained = resources
    #expect(resources?.format == 48_000)
    #expect(resources?.tapID == 11)
    #expect(resources?.aggregateID == 22)
    #expect(setup.live == [11, 22])
    #expect(setup.destroyed.isEmpty)
    if explicitClose {
        resources?.close()
        resources?.close()
        #expect(resources?.tapID == 0)
        #expect(resources?.aggregateID == 0)
        #expect(setup.live.isEmpty)
        #expect(setup.destroyed == [22, 11])
    }
    resources = nil
    #expect(retained == nil)
    #expect(setup.live.isEmpty)
    #expect(setup.destroyed == [22, 11])
}
