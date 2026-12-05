//
//  EventFiltersTests.swift
//  iWrestleTests
//
//  The filter sheet caches counts keyed by EventFilters, so equal filters
//  must hash alike and different ones must not collide.
//

import XCTest
import CoreLocation
@testable import iWrestle

final class EventFiltersTests: XCTestCase {

    func testEqualFiltersShareACachedCount() {
        var counts: [EventFilters: Int] = [.default: 42]
        var camps = EventFilters.default
        camps.eventType = .specific(.camp)
        counts[camps] = 3

        XCTAssertEqual(counts[EventFilters()], 42)
        XCTAssertEqual(counts[camps], 3)

        var back = camps
        back.eventType = .all
        XCTAssertEqual(counts[back], 42, "switching a chip back finds the first answer")
    }

    func testDistanceWithoutALocationNeedsOne() {
        var near = EventFilters.default
        near.distance = .under50
        XCTAssertNil(near.predicates(userLocation: nil))
        XCTAssertNotNil(near.predicates(userLocation: CLLocation(latitude: 41.2, longitude: -79.4)))
    }

    func testAnyDistanceNeedsNoLocation() {
        XCTAssertNotNil(EventFilters.default.predicates(userLocation: nil))
    }

    func testAStateIgnoresASavedDistance() throws {
        let pennsylvania = try XCTUnwrap(USState(code: "PA"))
        var near = EventFilters.default
        near.distance = .under50
        XCTAssertEqual(near.effective(searchState: pennsylvania), .default)
        XCTAssertEqual(near.effective(searchState: nil), near)
    }

    /// With location off, a filtered search stays near the picked state
    /// instead of reaching the whole country, and a saved distance choice
    /// (which needs a location) doesn't block it.
    func testAStateKeepsAFilteredSearchNearIt() throws {
        let pennsylvania = try XCTUnwrap(USState(code: "PA"))
        var camps = EventFilters.default
        camps.eventType = .specific(.camp)
        camps.distance = .under50

        let predicates = try XCTUnwrap(camps.predicates(userLocation: nil, searchState: pennsylvania))
        let distance = predicates.filter { $0.predicateFormat.contains("distanceToLocation") }
        XCTAssertEqual(distance.count, 1)

        let near = CLLocation(latitude: 40.44, longitude: -80.0)      // Pittsburgh
        let far = CLLocation(latitude: 34.05, longitude: -118.24)     // Los Angeles
        let format = "distanceToLocation:fromLocation:(location, %@) < %f"
        let limit = EventFilters.stateRadiusMiles.milesToMeters
        XCTAssertLessThan(near.distance(from: pennsylvania.center), limit)
        XCTAssertGreaterThan(far.distance(from: pennsylvania.center), limit)
        XCTAssertEqual(distance.first?.predicateFormat,
                       NSPredicate(format: format, pennsylvania.center, limit).predicateFormat)
    }
}
