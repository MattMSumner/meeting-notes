import Testing

@testable import CaptureCore

@Test func micRestartsKeepTheThreeSecondRetryAfterFailure() {
    var policy = MicRestartPolicy()
    policy.started(at: 0)

    let attempt1 = policy.beginAttempt(at: 2.999)

    #expect(!attempt1)
    let attempt2 = policy.beginAttempt(at: 3)
    #expect(attempt2)
    policy.failed("first restart failure")
    let attempt3 = policy.beginAttempt(at: 5.999)
    #expect(!attempt3)
    #expect(policy.pendingError == "first restart failure")
    let attempt4 = policy.beginAttempt(at: 6)
    #expect(attempt4)
    policy.failed("later restart failure")
    #expect(policy.pendingError == "first restart failure")
    let attempt5 = policy.beginAttempt(at: 9)
    #expect(attempt5)
    policy.succeeded()
    #expect(policy.pendingError == nil)
    let attempt6 = policy.beginAttempt(at: 11.999)
    #expect(!attempt6)
    let attempt7 = policy.beginAttempt(at: 12)
    #expect(attempt7)
    policy.failed("new loss after recovery")
    #expect(policy.pendingError == "new loss after recovery")
}

@Test func micCanRestartDuringInitialSetupBeforeTheFirstSuccessfulStart() {
    var policy = MicRestartPolicy()

    let attempt8 = policy.beginAttempt(at: 0)

    #expect(attempt8)
    policy.failed("setup configuration changed")
    policy.started(at: 0.5)
    #expect(policy.pendingError == nil)
    let attempt9 = policy.beginAttempt(at: 3.499)
    #expect(!attempt9)
    let attempt10 = policy.beginAttempt(at: 3.5)
    #expect(attempt10)
}
