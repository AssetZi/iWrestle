//
//  NotificationManager.swift
//  iWrestle
//
//  Created by Brock Zacherl on 12/18/25.
//

import Foundation
import Observation
import UserNotifications
import UIKit
import CoreLocation
import BackgroundTasks
import os

@Observable
final class NotificationManager {
    /// Counts matching events. Only the number is needed, so the app wires
    /// this to `countEvents`, which downloads no assets.
    typealias EventFetch = ([NSPredicate]) async throws -> Int

    var permissionGranted: Bool = false

    private let fetch: EventFetch
    /// Last refresh that produced a decision, so launch + first location fix
    /// + foregrounding in quick succession query CloudKit once, not three times.
    private var lastRefresh: Date?
    /// The picked state behind `lastRefresh`. Picking another one recounts
    /// at once, so the title names the state now chosen.
    private var lastRefreshState: USState?
    private var isRefreshing = false
    private static let refreshThrottle: TimeInterval = 15 * 60
    private let log = Logger(subsystem: "zacherlInvestmentsLLC.iWrestle", category: "WeeklyDigest")

    init(fetch: @escaping EventFetch) {
        self.fetch = fetch
        refreshAuthorizationStatus()
    }

    /// Shows the system sheet. Called at the first save, which gives the
    /// family a reason to say yes.
    func requestPermission() async {
        await request([.alert, .badge, .sound])
    }

    /// At launch: provisional authorization, so the Monday count reaches
    /// Notification Center before the family is asked. Shows no sheet, and
    /// does nothing once the family has answered.
    func requestQuietPermission() async {
        guard await authorizationStatus() == .notDetermined else { return }
        await request([.alert, .badge, .sound, .provisional])
    }

    /// Whether a save should show the system sheet: never asked, or only
    /// granted quietly at launch.
    static func asksOnSave(_ status: UNAuthorizationStatus) -> Bool {
        status == .notDetermined || status == .provisional
    }

    private func request(_ options: UNAuthorizationOptions) async {
        do {
            let granted = try await UNUserNotificationCenter.current().requestAuthorization(options: options)
            permissionGranted = granted
        } catch {
            log.error("Notification authorization failed: \(error.localizedDescription)")
        }
    }

    func refreshAuthorizationStatus() {
        Task {
            let settings = await UNUserNotificationCenter.current().notificationSettings()
            permissionGranted = Self.isAuthorized(settings.authorizationStatus)
        }
    }

    func authorizationStatus() async -> UNAuthorizationStatus {
        await UNUserNotificationCenter.current().notificationSettings().authorizationStatus
    }

    // MARK: - Saved-event reminders

    /// Adds or replaces the night-before reminder for a save. Does nothing
    /// once 7 PM the night before has passed, and iOS drops the request
    /// when notifications are off.
    func scheduleReminder(for event: SavedEvent) {
        guard let request = SavedEventReminder.request(for: event) else { return }
        // Added now, not in a Task, so an unsave right after removes it
        // rather than racing it.
        UNUserNotificationCenter.current().add(request) { [log] error in
            if let error { log.error("Could not schedule reminder: \(error.localizedDescription)") }
        }
    }

    func cancelReminders(ids: [String]) {
        let center = UNUserNotificationCenter.current()
        center.removePendingNotificationRequests(withIdentifiers: ids)
        center.removeDeliveredNotifications(withIdentifiers: ids)
    }

    func openAppSettings() {
        guard let url = URL(string: UIApplication.openSettingsURLString) else { return }
        if UIApplication.shared.canOpenURL(url) {
            UIApplication.shared.open(url, options: [:], completionHandler: nil)
        }
    }

    // MARK: - Weekly digest

    /// Recounts next week's nearby events and schedules, replaces, or
    /// withdraws the Monday notification. A fetch failure changes nothing.
    func refreshWeeklyDigest(source: WeeklyDigest.Source, now: Date = .now, force: Bool = false) async {
        if !force, source.state == lastRefreshState, let lastRefresh,
           now.timeIntervalSince(lastRefresh) < Self.refreshThrottle { return }
        // The first location fix and the return to foreground often land together.
        guard !isRefreshing else { return }
        isRefreshing = true
        defer { isRefreshing = false }

        let center = UNUserNotificationCenter.current()
        let settings = await center.notificationSettings()
        guard Self.isAuthorized(settings.authorizationStatus) else { return }

        guard let fireDate = WeeklyDigest.nextFireDate(after: now) else { return }
        let window = WeeklyDigest.window(firingAt: fireDate)
        let predicates = WeeklyDigest.predicates(location: source.location, window: window)

        let result: Result<Int, Error>
        do {
            result = .success(try await fetch(predicates))
        } catch {
            result = .failure(error)
        }

        switch WeeklyDigest.outcome(for: result, state: source.state, fireDate: fireDate) {
        case .schedule(let request):
            do {
                try await center.add(request)
                lastRefresh = now
                lastRefreshState = source.state
                log.info("Scheduled weekly digest for \(fireDate): \(request.content.title)")
            } catch {
                log.error("Could not schedule weekly digest: \(error.localizedDescription)")
            }
        case .removePending:
            center.removePendingNotificationRequests(withIdentifiers: [WeeklyDigest.requestIdentifier])
            lastRefresh = now
            lastRefreshState = source.state
            log.info("No events next week; weekly digest withdrawn")
        case .keepExisting:
            if case .failure(let error) = result {
                log.error("Weekly digest count failed; keeping existing: \(error.localizedDescription)")
            }
        }
    }

    /// Asks iOS to wake the app shortly before the next digest so its count
    /// is fresh even if the app is not opened. Replaces any earlier request.
    func submitBackgroundRefresh(now: Date = .now) {
        guard let fireDate = WeeklyDigest.nextFireDate(after: now) else { return }
        do {
            try BGTaskScheduler.shared.submit(WeeklyDigest.backgroundRefreshRequest(fireDate: fireDate))
        } catch {
            // Expected on the Simulator (unavailable) and when Background App Refresh is off.
            log.error("Could not submit background refresh: \(error.localizedDescription)")
        }
    }

    static func isAuthorized(_ status: UNAuthorizationStatus) -> Bool {
        status == .authorized || status == .provisional
    }
}
