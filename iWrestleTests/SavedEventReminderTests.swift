//
//  SavedEventReminderTests.swift
//  iWrestleTests
//
//  The reminder fires at 7 PM local the night before. Calendar math, not
//  "minus 24 hours", so these cover both daylight saving changes.
//

import XCTest
import UserNotifications
@testable import iWrestle

final class SavedEventReminderTests: XCTestCase {

    private let calendar: Calendar = {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "America/New_York")!
        return calendar
    }()

    private func date(_ year: Int, _ month: Int, _ day: Int, _ hour: Int = 0, _ minute: Int = 0) -> Date {
        calendar.date(from: DateComponents(year: year, month: month, day: day, hour: hour, minute: minute))!
    }

    private func event(on date: Date, name: String = "Interstate Classic") -> SavedEvent {
        SavedEvent(recordName: "rec-1", name: name, date: date, type: "Tournament", shortAddress: "")
    }

    func testFiresAtSevenTheNightBefore() {
        XCTAssertEqual(SavedEventReminder.fireDate(for: date(2027, 1, 16, 8), calendar: calendar),
                       date(2027, 1, 15, 19))
        // An event stored at midnight still belongs to its own day.
        XCTAssertEqual(SavedEventReminder.fireDate(for: date(2027, 1, 16), calendar: calendar),
                       date(2027, 1, 15, 19))
    }

    /// Clocks go forward at 2 AM on Sunday 2027-03-14.
    func testSpringForward() {
        XCTAssertEqual(SavedEventReminder.fireDate(for: date(2027, 3, 14, 9), calendar: calendar),
                       date(2027, 3, 13, 19))
        XCTAssertEqual(SavedEventReminder.fireDate(for: date(2027, 3, 15, 9), calendar: calendar),
                       date(2027, 3, 14, 19))
    }

    /// Clocks go back at 2 AM on Sunday 2027-11-07.
    func testFallBack() {
        XCTAssertEqual(SavedEventReminder.fireDate(for: date(2027, 11, 7, 9), calendar: calendar),
                       date(2027, 11, 6, 19))
        XCTAssertEqual(SavedEventReminder.fireDate(for: date(2027, 11, 8, 9), calendar: calendar),
                       date(2027, 11, 7, 19))
    }

    func testNoRequestOnceSevenHasPassed() {
        let saved = event(on: date(2027, 1, 16, 8))
        XCTAssertNotNil(SavedEventReminder.request(for: saved, now: date(2027, 1, 15, 18, 59), calendar: calendar))
        XCTAssertNil(SavedEventReminder.request(for: saved, now: date(2027, 1, 15, 19), calendar: calendar))
        XCTAssertNil(SavedEventReminder.request(for: saved, now: date(2027, 1, 16, 7), calendar: calendar))
    }

    func testRequestCopyAndIdentity() throws {
        let request = try XCTUnwrap(SavedEventReminder.request(
            for: event(on: date(2027, 1, 16, 8)), now: date(2027, 1, 10), calendar: calendar))
        XCTAssertEqual(request.identifier, "saved.rec-1")
        XCTAssertEqual(request.content.title, "Tomorrow: Interstate Classic")
        XCTAssertEqual(request.content.body, "Weigh-in times, directions, and registration are in iWrestle.")
        XCTAssertEqual(request.content.userInfo["recordName"] as? String, "rec-1")

        let trigger = try XCTUnwrap(request.trigger as? UNCalendarNotificationTrigger)
        XCTAssertFalse(trigger.repeats)
        let parts = trigger.dateComponents
        XCTAssertEqual([parts.year, parts.month, parts.day, parts.hour, parts.minute], [2027, 1, 15, 19, 0])
        XCTAssertEqual(parts.timeZone, calendar.timeZone)
    }

    func testIdentifierRoundTrip() {
        XCTAssertEqual(SavedEventReminder.recordName(fromIdentifier: "saved.abc-123"), "abc-123")
        XCTAssertNil(SavedEventReminder.recordName(fromIdentifier: WeeklyDigest.requestIdentifier))
    }
}
