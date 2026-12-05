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

/// Where a saved event is in CloudKit now.
nonisolated enum SavedEventLookup: Equatable {
    /// How far from the saved date a replacement record is looked for.
    static let searchWindow: TimeInterval = 45 * 24 * 60 * 60

    /// The same record.
    case same(Event)
    /// The record is gone, and one event with the same name and a nearby
    /// date has taken its place.
    case moved(Event)
    /// Gone, with nothing to take its place.
    case gone
}

@Observable
@MainActor
final class SavedEvents {
    static let limit = 50
    /// A save is kept for a day after its date, so a reminder or a link
    /// opened on the day still finds it. Home lists saves from today on.
    static let keepAfterStart: TimeInterval = 24 * 60 * 60

    private(set) var saved: [SavedEvent] = []

    private let defaults: UserDefaults
    private let now: () -> Date
    private let calendar: Calendar
    private let schedule: (SavedEvent) -> Void
    private let cancel: ([String]) -> Void
    private static let key = "savedEvents.v1"
    /// How often saves are checked against CloudKit while the app runs.
    static let reconcileInterval: TimeInterval = 6 * 60 * 60
    private var lastReconciled: Date?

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
        /// The event is gone; the save was removed.
        case removed
        /// CloudKit couldn't be reached; the save is kept.
        case offline
    }

    /// What opening a save comes to. A found event refreshes the snapshot,
    /// a replaced one moves the save to its new record, a gone one is
    /// unsaved, and an unreachable or unreadable one is kept.
    func resolveOpen(recordName: String, lookup: Result<SavedEventLookup?, Error>) -> OpenOutcome {
        switch lookup {
        case .success(.same(let event)):
            refresh(SavedEvent(event))
            return .open(event)
        case .success(.moved(let event)):
            replace(recordName: recordName, with: event)
            return .open(event)
        case .success(.gone):
            unsave(recordName: recordName)
            return .removed
        case .success(nil), .failure:
            return .offline
        }
    }

    /// Claims the next check against CloudKit, or returns false if one
    /// ran or started within `reconcileInterval`. Claiming up front stops
    /// the launch task and the first activation from both fetching.
    func beginReconcile() -> Bool {
        if let lastReconciled, now().timeIntervalSince(lastReconciled) < Self.reconcileInterval {
            return false
        }
        lastReconciled = now()
        return true
    }

    /// Gives the claim back after a check that couldn't reach CloudKit,
    /// so the next activation tries again.
    func reconcileFailed() {
        lastReconciled = nil
    }

    /// Brings saves in line with CloudKit so reminders follow date moves
    /// and cancellations even if the event is never opened. Saves missing
    /// from `lookups` are left alone.
    func reconcile(_ lookups: [String: SavedEventLookup]) {
        for (recordName, lookup) in lookups {
            switch lookup {
            case .same(let event): refresh(SavedEvent(event))
            case .moved(let event): replace(recordName: recordName, with: event)
            case .gone: unsave(recordName: recordName)
            }
        }
    }

    /// Moves a save to the record that replaced it, reminder included.
    private func replace(recordName: String, with event: Event) {
        guard isSaved(recordName) else { return }
        saved.removeAll { $0.recordName == recordName }
        cancel([SavedEventReminder.identifier(recordName: recordName)])
        let current = SavedEvent(event)
        if isSaved(current.recordName) {
            persist()
            refresh(current)
        } else {
            save(current)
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
