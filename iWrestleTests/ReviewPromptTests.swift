//
//  ReviewPromptTests.swift
//  iWrestleTests
//
//  The 30-day gap between rating requests.
//

import XCTest
@testable import iWrestle

final class ReviewPromptTests: XCTestCase {
    private let now = Date(timeIntervalSince1970: 1_800_000_000)
    private let day: TimeInterval = 24 * 60 * 60

    func testDueWhenNeverAsked() {
        XCTAssertTrue(ReviewPrompt.isDue(lastAsked: Date.distantPast.timeIntervalSince1970, now: now))
    }

    func testNotDueInsideThirtyDays() {
        XCTAssertFalse(ReviewPrompt.isDue(lastAsked: now.timeIntervalSince1970, now: now))
        XCTAssertFalse(ReviewPrompt.isDue(lastAsked: now.timeIntervalSince1970 - 29 * day, now: now))
    }

    func testDueAtThirtyDays() {
        XCTAssertTrue(ReviewPrompt.isDue(lastAsked: now.timeIntervalSince1970 - 30 * day, now: now))
    }
}
