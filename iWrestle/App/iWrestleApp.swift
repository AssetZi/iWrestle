//
//  iWrestleApp.swift
//  iWrestle
//
//  Created by Brock Zacherl on 11/25/25.
//

import SwiftUI
import UserNotifications

@main
struct iWrestleApp: App {
    @State var ck: CloudKitManager
    @State var locationManager: LocationManager = .init()
    @State var nm: NotificationManager
    @State var promo = CrossPromo()
    @State var logos: LogoManager
    @State var saved: SavedEvents
    @State var router: NotificationRouter
    @Environment(\.scenePhase) private var scenePhase

    init() {
        LaunchTiming.mark("app init")
        AppFonts.registerAll()
        // One CloudKitManager for the whole app; the weekly digest counts
        // events through the same instance the screens use.
        let ck = CloudKitManager()
        _ck = State(initialValue: ck)
        let nm = NotificationManager { predicates in
            try await ck.countEvents(predicates: predicates)
        }
        _nm = State(initialValue: nm)
        _saved = State(initialValue: SavedEvents(
            schedule: { nm.scheduleReminder(for: $0) },
            cancel: { nm.cancelReminders(ids: $0) }
        ))
        // Here and not in a view: a tap that cold-launches the app is
        // delivered before any view appears. The center holds it weakly;
        // the @State keeps it alive.
        let router = NotificationRouter()
        UNUserNotificationCenter.current().delegate = router
        _router = State(initialValue: router)
        _logos = State(initialValue: LogoManager { ids in
            try await ck.fetchLogos(for: ids)
        })
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(ck)
                .environment(locationManager)
                .environment(nm)
                .environment(promo)
                .environment(logos)
                .environment(saved)
                .environment(router)
                // Slate Sky Gold is dark-first; the app commits to it.
                .preferredColorScheme(.dark)
        }
        // Picks the promoted app only once the user can see the app, so
        // the background refresh below does not use up a rotation slot.
        .onChange(of: scenePhase, initial: true) { _, phase in
            guard phase == .active else { return }
            promo.activate()
            // Picks up saves made while notifications were off.
            saved.rescheduleAll()
        }
        // Sunday evening: recount so Monday's number is current even if the
        // app has not been opened. Re-arm first so next week is covered too.
        .backgroundTask(.appRefresh(WeeklyDigest.backgroundTaskIdentifier)) {
            await nm.submitBackgroundRefresh()
            // No live fix in the background; the saved values stand in.
            guard let source = WeeklyDigest.source(fix: nil,
                                                   lastKnown: LocationManager.lastKnownLocation,
                                                   denied: LocationManager.storedIsDenied,
                                                   chosenState: LocationManager.storedChosenState)
            else { return }
            await nm.refreshWeeklyDigest(source: source, force: true)
        }
    }
}
