//
//  HomeLoadTests.swift
//  iWrestleTests
//
//  The home feed's loads. A load the view replaced (say, on a new location
//  fix) must not show its result, a failed fetch says so, and a family with
//  location off searches from the state they picked.
//

import XCTest
import CloudKit
import CoreLocation
@testable import iWrestle

/// A load that waits until the test lets it finish.
@MainActor
private final class Gate {
    private var continuation: CheckedContinuation<Void, Never>?
    private var opened = false

    nonisolated deinit {}

    func wait() async {
        if opened { return }
        await withCheckedContinuation { continuation = $0 }
    }

    func open() {
        opened = true
        continuation?.resume()
        continuation = nil
    }
}

@MainActor
final class HomeLoadTests: XCTestCase {
    private let home = CLLocation(latitude: 41.2, longitude: -79.4)

    private let pennsylvania = USState(code: "PA")!

    private func isNoData(_ state: HomeViewState) -> Bool {
        if case .error(.noData) = state { return true }
        return false
    }

    private func isLoadFailed(_ state: HomeViewState) -> Bool {
        if case .error(.loadFailed) = state { return true }
        return false
    }

    // MARK: - LatestLoad

    func testASupersededLoadIsDroppedEvenWhenItFinishesLast() async {
        let loads = LatestLoad<String>()
        let first = Gate(), second = Gate()
        var shown: [String] = []

        let a = loads.start({ await first.wait(); return "old location" }) { shown.append($0) }
        let b = loads.start({ await second.wait(); return "new location" }) { shown.append($0) }
        second.open(); await b.value
        first.open(); await a.value

        XCTAssertEqual(shown, ["new location"])
    }

    func testASupersededLoadIsDroppedWhenItFinishesFirst() async {
        let loads = LatestLoad<String>()
        let first = Gate(), second = Gate()
        var shown: [String] = []

        let a = loads.start({ await first.wait(); return "old location" }) { shown.append($0) }
        let b = loads.start({ await second.wait(); return "new location" }) { shown.append($0) }
        first.open(); await a.value
        second.open(); await b.value

        XCTAssertEqual(shown, ["new location"])
    }

    func testALoneLoadIsShown() async {
        let loads = LatestLoad<String>()
        var shown: [String] = []
        await loads.start({ "events" }) { shown.append($0) }.value
        XCTAssertEqual(shown, ["events"])
    }

    // MARK: - HomeReload

    func testTheFirstFixLoadsWhenNothingHasBeenLoaded() {
        XCTAssertTrue(HomeReload.isNeeded(for: home, loadedFrom: nil))
    }

    /// The feed started from the last session's location; a fix across town
    /// must not throw that load away.
    func testAFixNearTheLoadedLocationDoesNotReload() {
        let acrossTown = CLLocation(latitude: 41.25, longitude: -79.4)   // ~3.5 miles
        XCTAssertFalse(HomeReload.isNeeded(for: acrossTown, loadedFrom: home))
        XCTAssertFalse(HomeReload.isNeeded(for: home, loadedFrom: home))
    }

    func testAFixFarFromTheLoadedLocationReloads() {
        let pittsburgh = CLLocation(latitude: 40.44, longitude: -80.0)   // ~60 miles
        XCTAssertTrue(HomeReload.isNeeded(for: pittsburgh, loadedFrom: home))
    }

    // MARK: - HomeViewState.after

    func testEventsLoad() throws {
        let event = try XCTUnwrap(Event(safeRecord: TestRecords.event(location: home)))
        guard case .loaded(let list) = HomeViewState.after(.success([event]), userLocation: home) else {
            return XCTFail("expected a loaded list")
        }
        XCTAssertEqual(list.events.count, 1)
    }

    func testNoEventsIsEmpty() {
        XCTAssertTrue(isNoData(HomeViewState.after(.success([]), userLocation: home)))
    }

    /// A superseded load's state is never delivered, so an error that is
    /// shown is real: every error, cancellation types included, maps to
    /// "Can't load events", not to an empty calendar.
    func testEveryErrorThatArrivesIsLoadFailed() {
        for error: Error in [CKError(.networkUnavailable), CKError(.operationCancelled),
                             URLError(.cancelled), CancellationError()] {
            XCTAssertTrue(isLoadFailed(HomeViewState.after(.failure(error), userLocation: home)), "\(error)")
            XCTAssertTrue(isLoadFailed(HomeViewState.after(.failure(error), userLocation: nil)), "\(error)")
        }
    }

    func testEventsLoadFromAStateWithoutALocation() throws {
        let event = try XCTUnwrap(Event(safeRecord: TestRecords.event(location: home)))
        guard case .loaded(let list) = HomeViewState.after(.success([event]), userLocation: nil) else {
            return XCTFail("expected a loaded list")
        }
        XCTAssertEqual(list.events.count, 1)
    }

    // MARK: - HomeOrigin

    func testDeniedWithAStateSearchesFromIt() {
        let origin = HomeOrigin.resolve(fix: nil, lastKnown: home, denied: true, chosenState: pennsylvania)
        XCTAssertEqual(origin, .state(pennsylvania))
        XCTAssertNil(origin.userLocation)
    }

    func testDeniedWithoutAStateAsksForOne() {
        XCTAssertEqual(HomeOrigin.resolve(fix: nil, lastKnown: home, denied: true, chosenState: nil), .needsState)
        XCTAssertEqual(HomeOrigin.resolve(fix: nil, lastKnown: nil, denied: true, chosenState: nil), .needsState)
    }

    func testALiveFixBeatsAChosenState() {
        let origin = HomeOrigin.resolve(fix: home, lastKnown: nil, denied: false, chosenState: pennsylvania)
        XCTAssertEqual(origin, .location(home))
        XCTAssertEqual(origin.userLocation, home)
    }

    /// Permission not answered yet: a returning user's last location still
    /// goes out at launch, ahead of a state picked in an earlier session.
    func testTheLastLocationBeatsAStateWhileNotDenied() {
        XCTAssertEqual(HomeOrigin.resolve(fix: nil, lastKnown: home, denied: false, chosenState: pennsylvania),
                       .location(home))
    }

    func testAStateLoadsBeforePermissionIsAnswered() {
        XCTAssertEqual(HomeOrigin.resolve(fix: nil, lastKnown: nil, denied: false, chosenState: pennsylvania),
                       .state(pennsylvania))
    }

    /// What a load leaves as "loaded from" decides whether the next fix
    /// reloads. After the location error or a state's list there is none,
    /// so a fix that comes back next to the old one still loads.
    func testAFixAlwaysLoadsAfterTheLocationErrorOrAState() {
        let needsState = HomeOrigin.resolve(fix: nil, lastKnown: home, denied: true, chosenState: nil)
        XCTAssertNil(needsState.userLocation)
        XCTAssertNil(needsState.searchCentre)
        XCTAssertTrue(HomeReload.isNeeded(for: home, loadedFrom: needsState.userLocation))

        let state = HomeOrigin.state(pennsylvania)
        XCTAssertEqual(state.searchState, pennsylvania)
        XCTAssertEqual(state.searchCentre?.coordinate.latitude, pennsylvania.latitude)
        XCTAssertTrue(HomeReload.isNeeded(for: home, loadedFrom: state.userLocation))

        let location = HomeOrigin.location(home)
        XCTAssertNil(location.searchState)
        XCTAssertEqual(location.searchCentre, home)
        XCTAssertFalse(HomeReload.isNeeded(for: home, loadedFrom: location.userLocation))
    }

    func testNothingYetAndNotDeniedWaits() {
        XCTAssertEqual(HomeOrigin.resolve(fix: nil, lastKnown: nil, denied: false, chosenState: nil), .waiting)
    }
}

final class LocationPermissionTests: XCTestCase {
    func testRestrictedIsTreatedAsDenied() {
        XCTAssertTrue(LocationManager.isDenied(.denied))
        XCTAssertTrue(LocationManager.isDenied(.restricted))
        XCTAssertFalse(LocationManager.isDenied(.authorizedWhenInUse))
        XCTAssertFalse(LocationManager.isDenied(.authorizedAlways))
        XCTAssertFalse(LocationManager.isDenied(.notDetermined))
    }
}
