//
//  CityLookupTests.swift
//  iWrestleTests
//
//  The city line and one-line address built from a placemark on iOS 17 and 18.
//

import MapKit
import XCTest
@testable import iWrestle

final class CityLookupTests: XCTestCase {
    func testCityAndRegion() {
        XCTAssertEqual(CityLookup.cityLine(locality: "Clarion", region: "PA"), "Clarion, PA")
    }

    func testOnePartMissing() {
        XCTAssertEqual(CityLookup.cityLine(locality: "Clarion", region: nil), "Clarion")
        XCTAssertEqual(CityLookup.cityLine(locality: nil, region: "PA"), "PA")
        XCTAssertEqual(CityLookup.cityLine(locality: "", region: "PA"), "PA")
    }

    func testNothingToShow() {
        XCTAssertNil(CityLookup.cityLine(locality: nil, region: nil))
        XCTAssertNil(CityLookup.cityLine(locality: "", region: ""))
    }

    func testAddressKeepsSingleSpaces() {
        XCTAssertEqual(MKMapItem.oneLine("219 Liberty St, Clarion, PA  16214, United States"),
                       "219 Liberty St, Clarion, PA 16214, United States")
    }

    func testEmptyAddressIsNil() {
        XCTAssertNil(MKMapItem.oneLine(nil))
        XCTAssertNil(MKMapItem.oneLine("  "))
    }
}
