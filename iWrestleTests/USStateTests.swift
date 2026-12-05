//
//  USStateTests.swift
//  iWrestleTests
//
//  The state list behind the picker for families with location off.
//

import XCTest
@testable import iWrestle

final class USStateTests: XCTestCase {
    func testFiftyStatesAndDC() {
        XCTAssertEqual(USState.all.count, 51)
        XCTAssertNotNil(USState(code: "DC"))
    }

    func testCodesAndNamesAreUnique() {
        XCTAssertEqual(Set(USState.all.map(\.code)).count, USState.all.count)
        XCTAssertEqual(Set(USState.all.map(\.name)).count, USState.all.count)
    }

    func testSortedByName() {
        XCTAssertEqual(USState.all.map(\.name), USState.all.map(\.name).sorted())
    }

    /// Catches a swapped or mistyped coordinate: every centre sits inside
    /// the box from Hawaii to Maine and Alaska.
    func testCentresAreInTheUS() {
        for state in USState.all {
            XCTAssertTrue((18...72).contains(state.latitude), state.code)
            XCTAssertTrue((-180 ... -66).contains(state.longitude), state.code)
        }
    }

    func testCodeRoundTrips() {
        for state in USState.all {
            XCTAssertEqual(USState(code: state.code), state)
        }
        XCTAssertNil(USState(code: "XX"))
    }
}
