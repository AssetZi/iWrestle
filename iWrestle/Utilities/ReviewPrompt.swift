//
//  ReviewPrompt.swift
//  iWrestle
//
//  When the app may ask for an App Store rating. The ask follows something
//  the family got from the app (an event saved, a trip to register), and
//  comes at most once in `interval`.
//

import Foundation

nonisolated enum ReviewPrompt {
    static let interval: TimeInterval = 30 * 24 * 60 * 60

    /// How long a save's own animation gets before the system sheet covers it.
    static let delayAfterSave: Duration = .seconds(1.2)

    /// Whether a save may be followed by the request. Not the save that just
    /// showed the notification permission sheet, and not one that shows the
    /// "turn on notifications" hint, so the family sees one thing at a time.
    static func followsSave(askedPermission: Bool, notificationsOn: Bool) -> Bool {
        !askedPermission && notificationsOn
    }

    /// `lastAsked` is seconds since 1970, as `@AppStorage` keeps it.
    static func isDue(lastAsked: TimeInterval, now: Date = .now) -> Bool {
        now.timeIntervalSince1970 - lastAsked >= interval
    }
}
