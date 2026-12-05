//
//  HomeView.swift
//  iWrestle
//
//  Created by Brock Zacherl on 11/26/25.
//

import SwiftUI
import MapKit
import CloudKit

struct HomeView: View {
    @Environment(CloudKitManager.self) var ck
    @Environment(LocationManager.self) var lm
    @Environment(LogoManager.self) var logos
    @Environment(SavedEvents.self) private var saved
    @Binding var path: NavigationPath
    /// A reminder tap's event, handed over by RootView.
    @Binding var reminderToOpen: String?
    @Environment(\.tabBarInset) private var tabBarInset
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize

    @State private var viewState: HomeViewState = .loading
    /// A new load cancels the one in flight, so the latest location or
    /// filters always win and a superseded load never shows its result.
    @State private var loads = LatestLoad<HomeLoad>()
    /// Where the latest load searched from: the live fix, or the last
    /// session's when this one has none yet.
    @State private var loadLocation: CLLocation?
    /// The state the latest load searched from, when there was no location.
    /// While set, no distances show: the state's centre isn't where the
    /// family is.
    @State private var loadState: USState?
    @State private var showStatePicker = false
    /// The logo fetch for the list on screen; a new list cancels it so its
    /// own logos are not queued behind rows that are gone.
    @State private var logoLoad: Task<Void, Never>?
    @State private var showFilter = false
    @State private var filters: EventFilters = .default
    @State private var viewMode: ViewMode = .list
    @State private var selectedPin: Event.ID?
    /// Which promo the "No events found" screen shows, set with it: nothing
    /// nearby and filters that match nothing are tracked apart. A failed
    /// fetch shows none: it is usually no network, where the App Store card
    /// a tap opens can't load, and those taps would muddy both campaigns.
    @State private var emptyCampaign: PromoCampaign?
    /// The save being fetched so it can open; its row shows a spinner.
    @State private var openingSaved: String?
    @State private var openTask: Task<Void, Never>?
    @State private var openFailure: SavedOpenFailure?

    enum ViewMode { case list, map }

    private var title: String {
        if let loadState { return "Events near\n\(loadState.name)." }
        return "Events near\n\(lm.userCity ?? "you")."
    }

    var body: some View {
        NavigationStack(path: $path) {
            VStack(spacing: 0) {
                ScreenHeader(eyebrow: "Nearby · \(Date().monthYearLabel)", title: title) {
                    HStack(spacing: 8) {
                        IconButton(icon: .search, accessibilityLabel: "Search events") {
                            path.append(AppRoute.search)
                        }
                        IconButton(icon: viewMode == .list ? .map : .list,
                                   accessibilityLabel: viewMode == .list ? "Show map" : "Show list") {
                            withAnimation(Motion.normal) {
                                viewMode = viewMode == .list ? .map : .list
                                selectedPin = nil
                            }
                        }
                        IconButton(icon: .slidersHorizontal,
                                   badge: !appliedFilters.isDefault,
                                   accessibilityLabel: "Filter events") {
                            showFilter = true
                        }
                    }
                }

                content
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            .safeAreaPadding(.bottom, tabBarInset)
            .canvas()
            .toolbar(.hidden, for: .navigationBar)
            .navigationDestination(for: AppRoute.self) { route in
                switch route {
                case .eventDetail(let event):
                    EventDetailView(event: event)
                case .reminderEvent(let event):
                    EventDetailView(event: event, fromReminder: true)
                case .search:
                    EventSearchView()
                default:
                    EmptyView()
                }
            }
            .task(id: lm.userCoordinates?.latitude) {
                if let fix = lm.userLocation {
                    // A load from the last session's location is already
                    // running or shown. Restarting it for a fix a few miles
                    // away would throw that work out for the same events.
                    guard HomeReload.isNeeded(for: fix, loadedFrom: loadLocation) else { return }
                    // A state's list can't stay up under the fix's title
                    // and miles while the new load runs.
                    if loadState != nil { viewState = .loading }
                    await reload().value
                } else if case .loading = viewState {
                    await reload().value
                }
            }
            .onChange(of: lm.isPermissionDenied) { _, denied in
                // Reloads so a search started from the last session's
                // location does not show after permission was taken away.
                // A list already loaded from the picked state is still right.
                if denied == true, lm.userLocation == nil, loadState == nil {
                    viewState = .loading
                    reload()
                }
            }
            .onChange(of: lm.chosenState) {
                viewState = .loading
                reload()
            }
            // RootView has already switched to this tab.
            .onChange(of: reminderToOpen, initial: true) { _, recordName in
                guard let recordName else { return }
                reminderToOpen = nil
                openSaved(recordName, fromReminder: true)
            }
            .alert(openFailure?.title ?? "", isPresented: Binding(
                get: { openFailure != nil }, set: { if !$0 { openFailure = nil } }
            )) {
                Button("OK", role: .cancel) {}
            } message: {
                Text(openFailure?.message ?? "")
            }
            .sheet(isPresented: $showFilter) {
                EventsFilterView(filters: filters, currentCount: loadedCount, searchState: loadState) { applied in
                    filters = applied
                    viewState = .loading
                    reload()
                }
            }
            .sheet(isPresented: $showStatePicker) {
                StatePickerView()
            }
        }
    }

    @ViewBuilder
    private var content: some View {
        switch viewState {
        case .loading:
            EventsListSkeleton()
                .transition(.opacity)
        case .loaded(let list):
            switch viewMode {
            case .list:
                EventsListView(list: list, userLocation: distanceOrigin,
                               saved: saved.upcoming, openingSaved: openingSaved) {
                    openSaved($0.recordName, fromReminder: false)
                }
                    .refreshable { await reload().value }
                    .transition(.opacity)
            case .map:
                EventsMapView(events: list.events, userLocation: distanceOrigin, selected: $selectedPin)
                    .transition(.opacity)
            }
        case .error(let error):
            ErrorViewiWrestle(error: error, retryTitle: error == .noData || error == .loadFailed ? "Try again" : nil) {
                if error == .locationError {
                    showStatePicker = true
                } else {
                    viewState = .loading
                    reload()
                }
            }
            // Saves stay reachable when the feed has nothing to show.
            .safeAreaInset(edge: .top) {
                if !saved.upcoming.isEmpty {
                    SavedSection(saved: saved.upcoming, openingSaved: openingSaved) {
                        openSaved($0.recordName, fromReminder: false)
                    }
                    .padding(.horizontal, Theme.gutter)
                    .padding(.top, 6)
                }
            }
            // Nothing nearby is a dead end, so offer something else to try.
            // Left out at accessibility text sizes, where the message and
            // "Try again" need the whole screen.
            .safeAreaInset(edge: .bottom) {
                if error == .noData, let emptyCampaign, !dynamicTypeSize.isAccessibilitySize {
                    PromoSlot(campaign: emptyCampaign)
                        .padding(.horizontal, Theme.gutter)
                        .padding(.bottom, 12)
                        .entrance(delay: 0.2)
                }
            }
        }
    }

    /// Where distances are measured from: the fix, or until it arrives the
    /// location the list was loaded for. None while searching from a state.
    private var distanceOrigin: CLLocation? {
        guard loadState == nil else { return nil }
        return lm.userLocation ?? loadLocation
    }

    /// The filters the list on screen was loaded with.
    private var appliedFilters: EventFilters {
        filters.effective(searchState: loadState)
    }

    /// How many events are on screen, or nil when no list is showing.
    private var loadedCount: Int? {
        if case .loaded(let list) = viewState { return list.events.count }
        return nil
    }

    // MARK: - Saved events

    /// Looks a saved event up and opens it. From a reminder it replaces
    /// whatever was pushed, so Back lands on the list, and it cancels a
    /// row tap still loading. `SavedEvents` decides what the lookup means
    /// for the save.
    private func openSaved(_ recordName: String, fromReminder: Bool) {
        if fromReminder {
            openTask?.cancel()
        } else if openTask != nil {
            return
        }
        openingSaved = recordName
        openTask = Task {
            let lookup: Result<SavedEventLookup?, Error>
            do {
                lookup = .success(try await lookUpSaved(recordName))
            } catch {
                lookup = .failure(error)
            }
            // A reminder tap took over; its own task finishes the job.
            guard !Task.isCancelled else { return }
            openingSaved = nil
            openTask = nil
            switch saved.resolveOpen(recordName: recordName, lookup: lookup) {
            case .open(let event):
                if fromReminder {
                    path = NavigationPath([AppRoute.reminderEvent(event)])
                } else {
                    path.append(AppRoute.eventDetail(event))
                }
            case .removed:
                openFailure = .removed
            case .offline:
                openFailure = .offline
            }
        }
    }

    private func lookUpSaved(_ recordName: String) async throws -> SavedEventLookup? {
        #if DEBUG
        if MockEvents.isEnabled {
            let event = (MockEvents.nearby + MockEvents.mine).first { $0.id.recordName == recordName }
            return event.map(SavedEventLookup.same) ?? .gone
        }
        #endif
        guard let save = saved.saved.first(where: { $0.recordName == recordName }) else { return .gone }
        return try await ck.lookUp([save])[recordName]
    }

    // MARK: - Loading

    /// Starts a load, cancelling any still in flight.
    @discardableResult
    private func reload() -> Task<Void, Never> {
        loads.start { await loadEvents() } deliver: { load in
            guard let state = load.state else { return }
            if case .loaded(let list) = state { LaunchTiming.mark("list shown (\(list.events.count) events)") }
            emptyCampaign = load.emptyCampaign
            viewState = state
            if case .loaded(let list) = state {
                logoLoad?.cancel()
                logoLoad = Task { await logos.load(list.events) }
            }
        }
    }

    /// What a fresh load ends in. A nil state leaves the screen as is (no
    /// location yet and permission not denied).
    ///
    /// Searches from the last session's location until this one has a fix,
    /// so a returning user's query goes out at launch and not after GPS.
    /// With location off it searches from the picked state's centre.
    private func loadEvents() async -> HomeLoad {
        #if DEBUG
        if MockEvents.isEnabled {
            loadLocation = lm.userLocation
            return HomeLoad(state: .loaded(EventList(MockEvents.feed, userLocation: lm.userLocation)))
        }
        #endif

        let origin = HomeOrigin.resolve(fix: lm.userLocation,
                                        lastKnown: LocationManager.lastKnownLocation,
                                        denied: lm.isPermissionDenied == true,
                                        chosenState: lm.chosenState)
        if origin == .waiting { return HomeLoad(state: nil) }
        // Only a search from a location leaves one behind, so a fix that
        // arrives after a state's list or the location error always loads.
        loadLocation = origin.userLocation
        loadState = origin.searchState
        guard let searchFrom = origin.searchCentre else {
            return HomeLoad(state: .error(.locationError))
        }
        let searchState = origin.searchState
        let requested = filters.effective(searchState: searchState)
        let userLocation = origin.userLocation

        LaunchTiming.mark("home load started")
        let result: Result<[Event], Error>
        do {
            if requested.isDefault {
                result = .success(try await fetchWithExpandingRadius(from: searchFrom))
            } else if let predicates = requested.predicates(userLocation: userLocation, searchState: searchState) {
                result = .success(try await ck.fetchEvents(predicates: predicates))
            } else {
                result = .success([])
            }
        } catch {
            result = .failure(error)
        }
        // Nothing nearby and filters that match nothing are tracked apart;
        // a failed fetch gets no promo (see `emptyCampaign`).
        let campaign: PromoCampaign? = switch result {
        case .success: requested.isDefault ? .empty : .filtered
        case .failure: nil
        }
        return HomeLoad(state: HomeViewState.after(result, userLocation: userLocation),
                        emptyCampaign: campaign)
    }

    func fetchWithExpandingRadius(from location: CLLocation) async throws -> [Event] {
        let radii: [Double] = [250, 500, 999]
        for radius in radii {
            // A newer load replaced this one; don't widen the search for it.
            try Task.checkCancellation()
            var predicates = [NSPredicate]()
            predicates.append(NSPredicate(
                format: "distanceToLocation:fromLocation:(location, %@) < %f",
                location,
                radius.milesToMeters
            ))
            if let interval = DateOptionsIWrestle.thisMonth.dateInterval() {
                predicates.append(NSPredicate(
                    format: "date >= %@ AND date < %@",
                    interval.start as CVarArg,
                    interval.end as CVarArg
                ))
            }
            let events = try await ck.fetchEvents(predicates: predicates, limit: FetchLimits.home)
            if !events.isEmpty { return events }
        }
        return []
    }
}

/// Why a saved event could not open.
enum SavedOpenFailure {
    case offline, removed

    var title: String {
        switch self {
        case .offline: "Couldn't open this event"
        case .removed: "This event is no longer listed"
        }
    }

    var message: String {
        switch self {
        case .offline: "Check your connection and try again."
        case .removed: "It may have been cancelled. It was removed from Saved."
        }
    }
}

/// Where the home feed searches from.
nonisolated enum HomeOrigin: Equatable {
    /// The live fix, or the last session's until it arrives.
    case location(CLLocation)
    /// Location is off and the family picked a state.
    case state(USState)
    /// Location is off and no state is picked: ask for one.
    case needsState
    /// No fix yet and permission not denied: leave the screen as is.
    case waiting

    /// A live fix always wins. The last session's location is used only
    /// while permission isn't denied, so a search from it doesn't show
    /// after location was turned off.
    static func resolve(fix: CLLocation?, lastKnown: CLLocation?,
                        denied: Bool, chosenState: USState?) -> HomeOrigin {
        if let fix { return .location(fix) }
        if !denied, let lastKnown { return .location(lastKnown) }
        if let chosenState { return .state(chosenState) }
        return denied ? .needsState : .waiting
    }

    /// Where distances are measured from; nil unless searching from a
    /// location.
    var userLocation: CLLocation? {
        if case .location(let location) = self { return location }
        return nil
    }

    /// The picked state, when the search goes out from one.
    var searchState: USState? {
        if case .state(let state) = self { return state }
        return nil
    }

    /// Where the search goes out from; nil when there is nothing to search
    /// from.
    var searchCentre: CLLocation? {
        userLocation ?? searchState?.center
    }
}

/// Whether a new location fix calls for loading the feed again.
nonisolated enum HomeReload {
    /// About ten miles. The feed searches 250 miles out, so a smaller move
    /// brings back the same events.
    static let moveThreshold: CLLocationDistance = 16_000

    static func isNeeded(for fix: CLLocation, loadedFrom: CLLocation?) -> Bool {
        guard let loadedFrom else { return true }
        return fix.distance(from: loadedFrom) > moveThreshold
    }
}

/// One finished home-feed load: the state to show and, for "No events
/// found", which promo campaign it belongs to.
struct HomeLoad {
    var state: HomeViewState?
    var emptyCampaign: PromoCampaign? = nil
}

enum HomeViewState {
    case loading
    case loaded(EventList)
    case error(iWrestleError)

    /// What a finished home-feed load shows. A superseded load's state is
    /// never delivered (`LatestLoad` drops it), so an error shown here is a
    /// real one. Keep this free of side effects: it runs for dropped loads.
    /// `userLocation` is nil when searching from a state; the list is then
    /// sorted without distance.
    static func after(_ result: Result<[Event], Error>, userLocation: CLLocation?) -> HomeViewState {
        switch result {
        case .success(let events):
            return events.isEmpty ? .error(.noData) : .loaded(EventList(events, userLocation: userLocation))
        case .failure:
            return .error(.loadFailed)
        }
    }
}
