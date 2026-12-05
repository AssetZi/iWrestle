//
//  SavedEvents.swift
//  iWrestle
//
//  Events a family has saved, kept on the phone only. Each save keeps a
//  snapshot (name, date, type, short address) so Home can list it without
//  a fetch, and schedules one reminder for 7 PM the night before.
//

import Foundation
import CloudKit
import Observation
import UserNotifications

/// What Home shows for a save, and what the reminder needs.
struct SavedEvent: Codable, Identifiable, Hashable {
    let recordName: String
    var name: String
    var date: Date
    /// Display title, such as "Tournament".
    var type: String
    /// "Venue · City", or whichever of the two the address has.
    var shortAddress: String

    var id: String { recordName }
}

extension SavedEvent {
    init(_ event: Event) {
        let parts = AddressParts(event.address)
        self.init(recordName: event.id.recordName,
                  name: event.name,
                  date: event.date,
                  type: event.typeTitle,
                  shortAddress: [parts.venue, parts.city].filter { !$0.isEmpty }.joined(separator: " · "))
    }
}

@Observable
@MainActor
final class SavedEvents {
    static let limit = 50
    /// A save stays listed until a day after it starts, so it is still
    /// there on the day of a two-day event.
    static let keepAfterStart: TimeInterval = 24 * 60 * 60

    private(set) var saved: [SavedEvent] = []

    private let defaults: UserDefaults
    private let now: () -> Date
    private let calendar: Calendar
    private let schedule: (SavedEvent) -> Void
    private let cancel: ([String]) -> Void
    private static let key = "savedEvents.v1"

    // Nothing to tear down, and an isolated deinit's executor hop crashes
    // libmalloc (Xcode 27.0) when a test releases an instance synchronously.
    nonisolated deinit {}

    /// - Parameters:
    ///   - schedule: adds or replaces the save's reminder.
    ///   - cancel: removes reminders by notification identifier.
    init(defaults: UserDefaults = .standard,
         now: @escaping () -> Date = { .now },
         calendar: Calendar = .current,
         schedule: @escaping (SavedEvent) -> Void,
         cancel: @escaping ([String]) -> Void) {
        self.defaults = defaults
        self.now = now
        self.calendar = calendar
        self.schedule = schedule
        self.cancel = cancel
        if let data = defaults.data(forKey: Self.key),
           let decoded = try? JSONDecoder().decode([SavedEvent].self, from: data) {
            saved = decoded
        }
        prune()
    }

    func isSaved(_ recordName: String) -> Bool {
        saved.contains { $0.recordName == recordName }
    }

    /// Saves dated today or later, soonest first.
    var upcoming: [SavedEvent] {
        let today = calendar.startOfDay(for: now())
        return saved.filter { $0.date >= today }.sorted { $0.date < $1.date }
    }

    func save(_ event: SavedEvent) {
        saved.removeAll { $0.recordName == event.recordName }
        // At the cap the earliest other save makes room, never this one.
        if saved.count >= Self.limit,
           let earliest = saved.min(by: { $0.date < $1.date }) {
            saved.removeAll { $0.recordName == earliest.recordName }
            cancel([SavedEventReminder.identifier(recordName: earliest.recordName)])
        }
        saved.append(event)
        persist()
        schedule(event)
    }

    /// Replaces a save's snapshot with the event as it is now, so a moved
    /// date moves the reminder and the Home row too. Ignores events that
    /// aren't saved and snapshots that haven't changed.
    func refresh(_ event: SavedEvent) {
        guard let index = saved.firstIndex(where: { $0.recordName == event.recordName }),
              saved[index] != event else { return }
        saved[index] = event
        persist()
        schedule(event)
    }

    enum OpenOutcome: Equatable {
        case open(Event)
        /// The record is gone; the save was removed.
        case removed
        /// CloudKit couldn't be reached; the save is kept.
        case offline
    }

    /// What opening a save comes to, given the fetch: a deleted event is
    /// unsaved, an unreachable one is kept, a found one refreshes its
    /// snapshot.
    func resolveOpen(recordName: String, fetched: Result<Event?, Error>) -> OpenOutcome {
        switch fetched {
        case .success(let event?):
            refresh(SavedEvent(event))
            return .open(event)
        case .success(nil):
            unsave(recordName: recordName)
            return .removed
        case .failure:
            return .offline
        }
    }

    func unsave(recordName: String) {
        guard isSaved(recordName) else { return }
        saved.removeAll { $0.recordName == recordName }
        persist()
        cancel([SavedEventReminder.identifier(recordName: recordName)])
    }

    /// Adds every upcoming reminder again. Same identifiers, so nothing
    /// doubles; picks up saves made while notifications were off.
    func rescheduleAll() {
        upcoming.forEach(schedule)
    }

    /// Drops saves more than a day past their start.
    private func prune() {
        let cutoff = now().addingTimeInterval(-Self.keepAfterStart)
        let stale = saved.filter { $0.date < cutoff }
        guard !stale.isEmpty else { return }
        saved.removeAll { $0.date < cutoff }
        persist()
        cancel(stale.map { SavedEventReminder.identifier(recordName: $0.recordName) })
    }

    private func persist() {
        if let data = try? JSONEncoder().encode(saved) {
            defaults.set(data, forKey: Self.key)
        }
    }
}

/// The night-before reminder as pure functions, like `WeeklyDigest`.
nonisolated enum SavedEventReminder {
    static let identifierPrefix = "saved."
    static let recordNameKey = "recordName"
    static let fireHour = 19

    static func identifier(recordName: String) -> String {
        identifierPrefix + recordName
    }

    static func recordName(fromIdentifier identifier: String) -> String? {
        guard identifier.hasPrefix(identifierPrefix) else { return nil }
        let name = String(identifier.dropFirst(identifierPrefix.count))
        return name.isEmpty ? nil : name
    }

    /// 7 PM on the day before the event's day. Calendar math, so a
    /// daylight saving change in between does not move it an hour.
    static func fireDate(for eventDate: Date, calendar: Calendar = .current) -> Date? {
        let day = calendar.startOfDay(for: eventDate)
        guard let dayBefore = calendar.date(byAdding: .day, value: -1, to: day) else { return nil }
        return calendar.date(bySettingHour: fireHour, minute: 0, second: 0, of: dayBefore)
    }

    /// Nil once 7 PM the night before has passed: a late save gets no reminder.
    static func request(for event: SavedEvent, now: Date = .now,
                        calendar: Calendar = .current) -> UNNotificationRequest? {
        guard let fireDate = fireDate(for: event.date, calendar: calendar), fireDate > now else { return nil }

        let content = UNMutableNotificationContent()
        content.title = "Tomorrow: \(event.name)"
        content.body = "Weigh-in times, directions, and registration are in iWrestle."
        content.sound = .default
        content.userInfo = [recordNameKey: event.recordName]

        var components = calendar.dateComponents([.year, .month, .day, .hour, .minute], from: fireDate)
        components.calendar = calendar
        components.timeZone = calendar.timeZone
        var trigger: UNNotificationTrigger = UNCalendarNotificationTrigger(dateMatching: components, repeats: false)

        #if DEBUG
        // Set IWRESTLE_REMINDER_DEBUG_SECONDS in the scheme to see the banner quickly.
        if let raw = ProcessInfo.processInfo.environment["IWRESTLE_REMINDER_DEBUG_SECONDS"],
           let seconds = TimeInterval(raw), seconds > 0 {
            trigger = UNTimeIntervalNotificationTrigger(timeInterval: seconds, repeats: false)
        }
        #endif

        return UNNotificationRequest(identifier: identifier(recordName: event.recordName),
                                     content: content, trigger: trigger)
    }
}
