//
//  CrossPromo.swift
//  iWrestle
//
//  Picks which of Brock's apps the banner shows this launch. One app per
//  session so every placement (`PromoCampaign`) agrees; the rotation
//  advances one slot per launch the user sees (`activate()`), with the
//  organizer app every other turn for organizers; a dismissed
//  app sits out for two weeks; the tagline is random but never the one
//  shown last time for that app.
//

import Foundation
import Observation

@Observable
@MainActor
final class CrossPromo {
    struct Placement: Equatable {
        let app: PromotedApp
        let tagline: String
    }

    /// What a detail screen opened from a reminder shows, and the campaign
    /// its taps count toward.
    struct ReminderPlacement: Equatable {
        let placement: Placement
        let campaign: PromoCampaign
    }

    /// Nil until `activate()`, when every app is dismissed, or after `dismiss()`.
    private(set) var current: Placement?
    /// App Store artwork for `current`, cached across launches so the tile
    /// draws as soon as the app is active, once a lookup has succeeded.
    private(set) var iconURL: URL?
    /// App Store artwork for the reminder app; see `loadReminderIcon()`.
    private(set) var reminderIconURL: URL?

    static let dismissalPeriod: TimeInterval = 14 * 24 * 60 * 60

    private let apps: [PromotedApp]
    private let defaults: UserDefaults
    /// Read when needed, not at launch: a process started in the background
    /// can be opened days later.
    private let now: () -> Date
    private let fetchIcon: Bool
    private let organizerAppID: String
    private let reminderAppID: String
    private var activated = false

    // Nothing to tear down, and an isolated deinit's executor hop crashes
    // libmalloc (Xcode 27.0) when a test releases an instance synchronously.
    nonisolated deinit {}

    init(apps: [PromotedApp] = PromotedApp.catalog,
         defaults: UserDefaults = .standard,
         now: @escaping () -> Date = { .now },
         fetchIcon: Bool = true,
         organizerAppID: String = PromotedApp.organizerAppID,
         reminderAppID: String = PromotedApp.reminderAppID) {
        self.apps = apps
        self.organizerAppID = organizerAppID
        self.reminderAppID = reminderAppID
        self.defaults = defaults
        self.now = now
        self.fetchIcon = fetchIcon

        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("-iWrestleResetPromo") {
            for key in defaults.dictionaryRepresentation().keys where key.hasPrefix(Keys.prefix) {
                defaults.removeObject(forKey: key)
            }
        }
        #endif
    }

    /// Picks this session's app the first time the app is on screen. A
    /// background launch (the Sunday refresh) never calls this, so it does
    /// not advance the rotation, use up a tagline, or look up an icon.
    /// Later calls, such as returning from the background, keep the pick.
    func activate() {
        guard !activated else { return }
        activated = true

        let launch = defaults.integer(forKey: Keys.launchCount)
        defaults.set(launch + 1, forKey: Keys.launchCount)

        let available = apps.filter { !isDismissed($0) }
        let rotation: [PromotedApp]
        let turn: Int
        if let since = defaults.object(forKey: Keys.organizerSince) as? Int, launch >= since,
           let organizerRotation = organizerRotation(available) {
            // Counted from when they became an organizer, so their first
            // launch after that starts on the organizer app.
            rotation = organizerRotation
            turn = launch - since
        } else {
            rotation = weighted(available)
            turn = launch
        }
        guard !rotation.isEmpty else { return }

        let app = rotation[turn % rotation.count]
        let tagline = pickTagline(for: app)
        current = Placement(app: app, tagline: tagline)

        if let cached = defaults.string(forKey: Keys.iconURL(app.id)) {
            iconURL = URL(string: cached)
        }
        if fetchIcon {
            Task { @MainActor in await lookupIcon(for: app) }
        }
    }

    /// Records that this user has posted an event. From their next launch,
    /// the organizer app takes every other turn, starting with that launch.
    /// The current session keeps its pick.
    func markOrganizer() {
        guard defaults.object(forKey: Keys.organizerSince) == nil else { return }
        // Before `activate()` this launch hasn't been counted yet; skip it.
        let nextLaunch = defaults.integer(forKey: Keys.launchCount) + (activated ? 0 : 1)
        defaults.set(nextLaunch, forKey: Keys.organizerSince)
    }

    /// Hides the current app for `dismissalPeriod` and clears every placement.
    func dismiss() {
        guard let app = current?.app else { return }
        dismiss(appID: app.id)
    }

    /// Hides one app for `dismissalPeriod`, and clears the session's
    /// placements if it is the session's app.
    func dismiss(appID: String) {
        defaults.set(now().timeIntervalSince1970, forKey: Keys.dismissed(appID))
        if current?.app.id == appID { current = nil }
    }

    // MARK: - Reminder

    /// The reminder app with its weigh-in line, unless it is dismissed;
    /// then the session's app on the ordinary detail campaign; else nil.
    func reminderPlacement() -> ReminderPlacement? {
        if let app = apps.first(where: { $0.id == reminderAppID }), !isDismissed(app) {
            return ReminderPlacement(placement: Placement(app: app, tagline: PromotedApp.reminderTagline),
                                     campaign: .reminder)
        }
        return current.map { ReminderPlacement(placement: $0, campaign: .detail) }
    }

    /// Fills `reminderIconURL` from the cache, then from the App Store.
    func loadReminderIcon() async {
        guard reminderIconURL == nil,
              let app = apps.first(where: { $0.id == reminderAppID }) else { return }
        if let cached = defaults.string(forKey: Keys.iconURL(app.id)) {
            reminderIconURL = URL(string: cached)
            return
        }
        guard fetchIcon else { return }
        await lookupIcon(for: app)
    }

    // MARK: - Selection

    private func weighted(_ apps: [PromotedApp]) -> [PromotedApp] {
        apps.flatMap { app in Array(repeating: app, count: max(app.weight, 1)) }
    }

    /// The organizer app before each of the others, or nil when it has been
    /// dismissed. The organizer
    /// app's own `weight` is ignored here; every other turn is already more.
    private func organizerRotation(_ available: [PromotedApp]) -> [PromotedApp]? {
        guard let organizerApp = available.first(where: { $0.id == organizerAppID })
        else { return nil }
        let others = weighted(available.filter { $0.id != organizerAppID })
        guard !others.isEmpty else { return [organizerApp] }
        return others.flatMap { [organizerApp, $0] }
    }

    private func isDismissed(_ app: PromotedApp) -> Bool {
        let stamp = defaults.double(forKey: Keys.dismissed(app.id))
        guard stamp > 0 else { return false }
        return now().timeIntervalSince1970 - stamp < Self.dismissalPeriod
    }

    private func pickTagline(for app: PromotedApp) -> String {
        let last = defaults.string(forKey: Keys.lastTagline(app.id))
        let pool = app.taglines.filter { $0 != last }
        let tagline = (pool.isEmpty ? app.taglines : pool).randomElement() ?? app.name
        defaults.set(tagline, forKey: Keys.lastTagline(app.id))
        return tagline
    }

    // MARK: - Icon

    private struct Lookup: Decodable {
        struct Result: Decodable { let artworkUrl512: String }
        let results: [Result]
    }

    @MainActor
    private func lookupIcon(for app: PromotedApp) async {
        guard let url = URL(string: "https://itunes.apple.com/lookup?id=\(app.id)") else { return }
        guard let (data, _) = try? await URLSession.shared.data(from: url),
              let lookup = try? JSONDecoder().decode(Lookup.self, from: data),
              let artwork = lookup.results.first?.artworkUrl512,
              let artworkURL = URL(string: artwork) else { return }
        defaults.set(artwork, forKey: Keys.iconURL(app.id))
        if current?.app.id == app.id { iconURL = artworkURL }
        if app.id == reminderAppID { reminderIconURL = artworkURL }
    }

    // MARK: - Keys

    private enum Keys {
        static let prefix = "crossPromo."
        static let launchCount = prefix + "launchCount"
        static let organizerSince = prefix + "organizerSince"
        static func dismissed(_ id: String) -> String { prefix + "dismissed." + id }
        static func lastTagline(_ id: String) -> String { prefix + "lastTagline." + id }
        static func iconURL(_ id: String) -> String { prefix + "iconURL." + id }
    }
}
