//
//  NotificationRouter.swift
//  iWrestle
//
//  Turns a notification tap into somewhere to go. A night-before reminder
//  opens that event; the Monday digest opens the Events tab. Set as the
//  notification center's delegate in `iWrestleApp.init`, before launch
//  finishes, or a tap that cold-launches the app is never delivered.
//

import Foundation
import Observation
import UserNotifications

@Observable
final class NotificationRouter: NSObject, UNUserNotificationCenterDelegate {
    enum Tap: Equatable {
        case savedEvent(recordName: String)
        case digest
    }

    /// The tap waiting to be handled. The screen that handles it sets this
    /// back to nil.
    var pending: Tap?

    nonisolated static func tap(forIdentifier identifier: String) -> Tap? {
        if let recordName = SavedEventReminder.recordName(fromIdentifier: identifier) {
            return .savedEvent(recordName: recordName)
        }
        if identifier == WeeklyDigest.requestIdentifier { return .digest }
        return nil
    }

    /// The completion-handler form, not `async`: UIKit requires the handler
    /// to run on the main thread, and the async form returned off it and
    /// crashed a cold launch from a reminder tap.
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
                                            didReceive response: UNNotificationResponse,
                                            withCompletionHandler completionHandler: @escaping () -> Void) {
        let tap = response.actionIdentifier == UNNotificationDefaultActionIdentifier
            ? Self.tap(forIdentifier: response.notification.request.identifier)
            : nil
        DispatchQueue.main.async {
            MainActor.assumeIsolated {
                if let tap { self.pending = tap }
            }
            completionHandler()
        }
    }

    /// Shows notifications that arrive while the app is open as a banner,
    /// reminders and the Monday digest alike, instead of dropping them.
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
                                            willPresent notification: UNNotification,
                                            withCompletionHandler completionHandler:
                                                @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .list, .sound])
    }
}
