//
//  SavedEventsTests.swift
//  iWrestleTests
//
//  Saves live on the phone only. These pin the round trip through
//  UserDefaults, the 50-save cap, the launch prune, and that every save
//  and unsave schedules or cancels the matching reminder.
//

import XCTest
import CloudKit
@testable import iWrestle

final class SavedEventsTests: XCTestCase {
    private var defaults: UserDefaults!
    private let suite = "SavedEventsTests"
    private var scheduled: [String] = []
    private var cancelled: [String] = []
    private let now = Date(timeIntervalSince1970: 1_800_000_000)

    override func setUp() {
        super.setUp()
        defaults = UserDefaults(suiteName: suite)
        defaults.removePersistentDomain(forName: suite)
        scheduled = []
        cancelled = []
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: suite)
        super.tearDown()
    }

    private func store(now: Date? = nil) -> SavedEvents {
        let at = now ?? self.now
        var utc = Calendar(identifier: .gregorian)
        utc.timeZone = TimeZone(identifier: "UTC")!
        return SavedEvents(defaults: defaults, now: { at }, calendar: utc,
                           schedule: { [unowned self] in scheduled.append($0.recordName) },
                           cancel: { [unowned self] in cancelled.append(contentsOf: $0) })
    }

    private func saved(_ name: String, daysFromNow days: Double) -> SavedEvent {
        SavedEvent(recordName: name, name: "Event \(name)",
                   date: now.addingTimeInterval(days * 86_400),
                   type: "Tournament", shortAddress: "Gym · Clarion, PA")
    }

    func testSaveSurvivesARelaunchAndUnsaveRemovesIt() {
        let first = store()
        first.save(saved("a", daysFromNow: 3))
        XCTAssertTrue(first.isSaved("a"))
        XCTAssertEqual(scheduled, ["a"])

        let second = store()
        XCTAssertEqual(second.saved.map(\.recordName), ["a"])
        second.unsave(recordName: "a")
        XCTAssertFalse(second.isSaved("a"))
        XCTAssertEqual(cancelled, [SavedEventReminder.identifier(recordName: "a")])
        XCTAssertTrue(store().saved.isEmpty)
    }

    func testSavingTheSameEventTwiceKeepsOneCopy() {
        let s = store()
        s.save(saved("a", daysFromNow: 3))
        s.save(saved("a", daysFromNow: 3))
        XCTAssertEqual(s.saved.count, 1)
    }

    func testTheFirstSaveOverFiftyDropsTheEarliest() {
        let s = store()
        for i in 0..<SavedEvents.limit {
            s.save(saved("e\(i)", daysFromNow: Double(i + 2)))
        }
        s.save(saved("new", daysFromNow: 100))
        XCTAssertEqual(s.saved.count, SavedEvents.limit)
        XCTAssertFalse(s.isSaved("e0"))
        XCTAssertTrue(s.isSaved("new"))
        XCTAssertEqual(cancelled, [SavedEventReminder.identifier(recordName: "e0")])
    }

    /// Saving this weekend's event with 50 later saves must keep it.
    func testTheCapNeverDropsTheSaveJustMade() {
        let s = store()
        for i in 0..<SavedEvents.limit {
            s.save(saved("e\(i)", daysFromNow: Double(i + 10)))
        }
        s.save(saved("soon", daysFromNow: 2))
        XCTAssertTrue(s.isSaved("soon"))
        XCTAssertFalse(s.isSaved("e0"))
        XCTAssertEqual(scheduled.last, "soon")
    }

    func testRefreshMovesAMovedEventsReminder() {
        let s = store()
        s.save(saved("a", daysFromNow: 3))
        scheduled = []
        var moved = saved("a", daysFromNow: 10)
        moved.name = "Event a (new date)"
        s.refresh(moved)
        XCTAssertEqual(s.saved.first?.date, moved.date)
        XCTAssertEqual(scheduled, ["a"])
        XCTAssertEqual(store().saved.first?.date, moved.date, "persisted")

        s.refresh(moved)
        XCTAssertEqual(scheduled, ["a"], "an unchanged snapshot schedules nothing")
        s.refresh(saved("not-saved", daysFromNow: 4))
        XCTAssertFalse(s.isSaved("not-saved"))
    }

    // MARK: - Opening a save

    private func liveEvent() -> Event {
        Event(safeRecord: TestRecords.event(name: "Interstate Classic"))!
    }

    func testOpeningAnEventThatIsGoneUnsavesIt() {
        let s = store()
        s.save(saved("a", daysFromNow: 3))
        XCTAssertEqual(s.resolveOpen(recordName: "a", fetched: .success(nil)), .removed)
        XCTAssertFalse(s.isSaved("a"))
    }

    func testOpeningWhileOfflineKeepsTheSave() {
        let s = store()
        s.save(saved("a", daysFromNow: 3))
        let offline = CKError(.networkUnavailable)
        XCTAssertEqual(s.resolveOpen(recordName: "a", fetched: .failure(offline)), .offline)
        XCTAssertTrue(s.isSaved("a"))
        XCTAssertTrue(cancelled.isEmpty)
    }

    func testOpeningAFoundEventRefreshesTheSnapshot() {
        let s = store()
        let event = liveEvent()
        let name = event.id.recordName
        s.save(SavedEvent(recordName: name, name: "Old name", date: now, type: "Camp", shortAddress: ""))
        XCTAssertEqual(s.resolveOpen(recordName: name, fetched: .success(event)), .open(event))
        XCTAssertEqual(s.saved.first?.name, "Interstate Classic")
    }

    /// The fetch's error mapping: only "unknown item" means gone.
    func testOnlyAMissingRecordDecodesAsGone() throws {
        XCTAssertNil(try FetchedEvent.decode(.failure(CKError(.unknownItem))))
        XCTAssertNil(try FetchedEvent.decode(nil))
        XCTAssertNotNil(try FetchedEvent.decode(.success(TestRecords.event())))
        XCTAssertThrowsError(try FetchedEvent.decode(.failure(CKError(.networkUnavailable))))
        XCTAssertThrowsError(try FetchedEvent.decode(.failure(CKError(.networkFailure))))
    }

    func testLaunchPrunesSavesMoreThanADayPast() {
        let s = store()
        s.save(saved("old", daysFromNow: 1))
        s.save(saved("recent", daysFromNow: 2))
        s.save(saved("soon", daysFromNow: 5))
        cancelled = []

        // Two days and an hour on: "old" is 25 h past, "recent" 1 h past.
        let later = store(now: now.addingTimeInterval(2 * 86_400 + 3_600))
        XCTAssertEqual(later.saved.map(\.recordName).sorted(), ["recent", "soon"])
        XCTAssertEqual(cancelled, [SavedEventReminder.identifier(recordName: "old")])
    }

    func testUpcomingIsSortedAndLeavesOutPastDays() {
        let s = store()
        s.save(saved("late", daysFromNow: 9))
        s.save(saved("early", daysFromNow: 2))
        s.save(saved("yesterday", daysFromNow: -0.9))
        XCTAssertEqual(s.upcoming.map(\.recordName), ["early", "late"])
    }

    func testRescheduleAllAddsEveryUpcomingReminderAgain() {
        let s = store()
        s.save(saved("a", daysFromNow: 2))
        s.save(saved("b", daysFromNow: 4))
        scheduled = []
        s.rescheduleAll()
        XCTAssertEqual(scheduled, ["a", "b"])
    }
}
