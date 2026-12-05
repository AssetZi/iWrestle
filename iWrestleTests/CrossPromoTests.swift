//
//  CrossPromoTests.swift
//  iWrestleTests
//
//  The cross-promo banner picks one app per launch the user sees. These pin
//  the rotation, background launches, the two-week dismissal and the
//  no-repeat tagline rule.
//

import XCTest
@testable import iWrestle

final class CrossPromoTests: XCTestCase {
    private var defaults: UserDefaults!
    private let suite = "CrossPromoTests"

    private let apps = [
        PromotedApp(id: "1", name: "One", taglines: ["a", "b", "c"]),
        PromotedApp(id: "2", name: "Two", taglines: ["only"]),
        PromotedApp(id: "3", name: "Three", taglines: ["x", "y"]),
    ]

    override func setUp() {
        super.setUp()
        defaults = UserDefaults(suiteName: suite)
        defaults.removePersistentDomain(forName: suite)
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: suite)
        super.tearDown()
    }

    /// A launch the user sees: the scene becomes active.
    private func launch(_ apps: [PromotedApp]? = nil, now: Date = .now) -> CrossPromo {
        let promo = backgroundLaunch(apps, now: now)
        promo.activate()
        return promo
    }

    /// A launch the user never sees, such as the Sunday app refresh.
    /// "3" stands in for Matlas, the app organizers see more often.
    private func backgroundLaunch(_ apps: [PromotedApp]? = nil, now: Date = .now) -> CrossPromo {
        CrossPromo(apps: apps ?? self.apps, defaults: defaults, now: { now },
                   fetchIcon: false, organizerAppID: "3", reminderAppID: "2")
    }

    func testOrganizersSeeTheOrganizerAppEveryOtherTurn() {
        launch().markOrganizer()
        let shown = (0..<5).map { _ in launch().current?.app.id }
        XCTAssertEqual(shown, ["3", "1", "3", "2", "3"])
    }

    func testBecomingAnOrganizerShowsTheOrganizerAppNextLaunch() {
        launch().markOrganizer()
        // The even rotation would show "2" here.
        let next = launch()
        XCTAssertEqual(next.current?.app.id, "3")
        // Marking again must not restart the order on "3".
        next.markOrganizer()
        XCTAssertEqual(launch().current?.app.id, "1")
    }

    /// Settings can load the user's events before the app is active; the
    /// session still keeps the even rotation's pick.
    func testMarkingBeforeTheAppIsActiveWaitsForTheNextLaunch() {
        let promo = backgroundLaunch()
        promo.markOrganizer()
        promo.activate()
        XCTAssertEqual(promo.current?.app.id, "1")
        XCTAssertEqual(launch().current?.app.id, "3")
    }

    func testAnOrganizerWhoDismissedTheOrganizerAppGetsTheEvenRotation() {
        let first = launch()
        first.markOrganizer()
        XCTAssertEqual(first.current?.app.id, "1")
        let second = launch()
        XCTAssertEqual(second.current?.app.id, "3")
        second.dismiss()
        let shown = (0..<3).map { _ in launch().current?.app.id }
        XCTAssertEqual(shown, ["1", "2", "1"])
    }

    func testBackgroundLaunchesDoNotAdvanceTheRotation() {
        XCTAssertEqual(launch().current?.app.id, "1")
        _ = backgroundLaunch()
        _ = backgroundLaunch()
        XCTAssertEqual(launch().current?.app.id, "2")
    }

    /// A process started in the background just before a dismissal expires,
    /// then opened just after, must judge the dismissal by the time it opens.
    func testDismissalIsJudgedWhenTheAppOpensNotWhenItLaunched() {
        var clock = Date(timeIntervalSince1970: 1_000_000)
        let one = [apps[0]]
        let first = CrossPromo(apps: one, defaults: defaults, now: { clock }, fetchIcon: false)
        first.activate()
        first.dismiss()

        clock.addTimeInterval(CrossPromo.dismissalPeriod - 60)
        let promo = CrossPromo(apps: one, defaults: defaults, now: { clock }, fetchIcon: false)
        clock.addTimeInterval(120)
        promo.activate()

        XCTAssertEqual(promo.current?.app.id, "1")
    }

    func testNothingIsPickedUntilTheAppIsActive() {
        XCTAssertNil(backgroundLaunch().current)
    }

    func testBecomingActiveAgainKeepsTheSessionsPick() {
        let promo = launch()
        promo.activate()
        XCTAssertEqual(promo.current?.app.id, "1")
        XCTAssertEqual(launch().current?.app.id, "2")
    }

    func testRotatesOneAppPerLaunchAndWraps() {
        let shown = (0..<4).map { _ in launch().current?.app.id }
        XCTAssertEqual(shown, ["1", "2", "3", "1"])
    }

    func testWeightRepeatsAnAppInTheCycle() {
        var weighted = apps
        weighted[0].weight = 2
        let shown = (0..<4).map { _ in launch(weighted).current?.app.id }
        XCTAssertEqual(shown, ["1", "1", "2", "3"])
    }

    func testDismissedAppSitsOutForTwoWeeks() {
        let start = Date()
        let first = launch(now: start)
        XCTAssertEqual(first.current?.app.id, "1")
        first.dismiss()
        XCTAssertNil(first.current)

        let later = (0..<3).map { _ in launch(now: start.addingTimeInterval(60)).current?.app.id }
        XCTAssertFalse(later.contains("1"))

        let afterTwoWeeks = start.addingTimeInterval(CrossPromo.dismissalPeriod + 1)
        let ids = (0..<3).map { _ in launch(now: afterTwoWeeks).current?.app.id }
        XCTAssertTrue(ids.contains("1"))
    }

    func testNothingShowsWhenEveryAppIsDismissed() {
        for _ in apps { launch().dismiss() }
        XCTAssertNil(launch().current)
    }

    func testTaglineNeverRepeatsBackToBack() {
        let one = [apps[0]]
        var previous: String?
        for _ in 0..<20 {
            let tagline = launch(one).current?.tagline
            XCTAssertNotNil(tagline)
            XCTAssertNotEqual(tagline, previous)
            previous = tagline
        }
    }

    func testSingleTaglineAppStillShows() {
        let two = [apps[1]]
        XCTAssertEqual(launch(two).current?.tagline, "only")
        XCTAssertEqual(launch(two).current?.tagline, "only")
    }

    /// Matlas, Weight Wingman and Fantasy Wrestling, matching the campaign
    /// links in App Store Connect. PinPoint Recruiting is not promoted.
    func testCatalogPromotesTheThreeTrackedApps() {
        XCTAssertEqual(PromotedApp.catalog.map(\.id), ["6810665499", "6740700573", "6504050060"])
    }

    /// These are the `ct=` values App Analytics groups installs by; renaming
    /// one starts a new row there.
    func testCampaignTokensPerPlacement() {
        XCTAssertEqual(PromoCampaign.allCases.map(\.rawValue),
                       ["iWrestle-list", "iWrestle-detail", "iWrestle-empty", "iWrestle-filtered",
                        "iWrestle-settings", "iWrestle-reminder"])
        XCTAssertEqual(AppLinks.appStoreProviderToken, "125547798")
    }

    // MARK: - Reminder-opened detail

    /// "2" stands in for Weight Wingman. The session shows "1", but a
    /// detail opened from a reminder shows Weight Wingman with its own line.
    func testReminderPlacementIsTheReminderAppOnItsOwnCampaign() {
        let promo = launch()
        XCTAssertEqual(promo.current?.app.id, "1")
        let reminder = promo.reminderPlacement()
        XCTAssertEqual(reminder?.placement.app.id, "2")
        XCTAssertEqual(reminder?.placement.tagline, PromotedApp.reminderTagline)
        XCTAssertEqual(reminder?.campaign, .reminder)
    }

    func testReminderFallsBackToTheSessionsAppWhenTheReminderAppIsDismissed() {
        let promo = launch()
        promo.dismiss(appID: "2")
        XCTAssertEqual(promo.current?.app.id, "1", "dismissing the reminder app leaves the session's app")
        let reminder = promo.reminderPlacement()
        XCTAssertEqual(reminder?.placement, promo.current)
        XCTAssertEqual(reminder?.campaign, .detail)
    }

    func testReminderShowsNothingWhenEverythingIsDismissed() {
        let promo = launch()
        promo.dismiss(appID: "2")
        promo.dismiss()
        XCTAssertNil(promo.reminderPlacement())
    }

    func testTheReminderAppIsWeightWingman() {
        XCTAssertEqual(PromotedApp.reminderAppID, "6740700573")
        XCTAssertEqual(PromotedApp.reminderTagline, "Weighing in tomorrow? Cutting weight doesn't have to suck.")
    }
}
