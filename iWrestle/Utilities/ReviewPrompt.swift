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

    /// `lastAsked` is seconds since 1970, as `@AppStorage` keeps it.
    static func isDue(lastAsked: TimeInterval, now: Date = .now) -> Bool {
        now.timeIntervalSince1970 - lastAsked >= interval
    }
}
