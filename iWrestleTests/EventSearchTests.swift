//
//  EventSearchTests.swift
//  iWrestleTests
//
//  Name search: what counts as a query, the CloudKit predicates it sends,
//  and the name check that keeps address and contact matches out.
//

import XCTest
import CloudKit
@testable import iWrestle

final class EventSearchTests: XCTestCase {

    private func event(_ name: String, address: String = "Gym, 1 Main St, Clarion, PA 16214") -> Event {
        let record = TestRecords.event(name: name)
        record[Event.Field.address] = address
        return Event(safeRecord: record)!
    }

    func testQueryNeedsTwoCharactersAfterTrimming() {
        XCTAssertNil(EventSearch.query(from: ""))
        XCTAssertNil(EventSearch.query(from: "  k  "))
        XCTAssertEqual(EventSearch.query(from: "  ki  "), "ki")
        XCTAssertNil(EventSearch.query(from: "!!"))
        XCTAssertEqual(EventSearch.query(from: "Rise   of\tthe "), "Rise of the")
    }

    func testWordsAreLowercasedAndFoldDiacritics() {
        XCTAssertEqual(EventSearch.words(in: "Café  CLASSIC"), ["cafe", "classic"])
    }

    func testPredicatesSearchTokensFromTodayOn() {
        let start = Date(timeIntervalSince1970: 1_800_000_000)
        let predicates = EventSearch.predicates(for: "Knights Novice", from: start)
        XCTAssertEqual(predicates.count, 2)
        XCTAssertEqual(predicates[0].predicateFormat, #"ALL tokenize:using:("knights", "Cdl") IN allTokens"#)
        XCTAssertTrue(predicates[1].predicateFormat.hasPrefix("date >= "))
    }

    /// CloudKit tokens are whole words: "Rumb" finds nothing. The last of
    /// several words is left out of the query and matched on the phone.
    func testTheLastOfSeveralWordsStaysOffTheQuery() {
        XCTAssertEqual(EventSearch.tokens(for: "Rumble"), "rumble")
        XCTAssertEqual(EventSearch.tokens(for: "rise of the knig"), "rise of the")
    }

    func testNameMustHoldEveryWord() {
        XCTAssertTrue(EventSearch.nameMatches(event("Rise Of The Knights Novice Tournament"), query: "knights novice"))
        XCTAssertTrue(EventSearch.nameMatches(event("Interstate Classic"), query: "INTERSTATE"))
        XCTAssertFalse(EventSearch.nameMatches(event("Interstate Classic"), query: "interstate open"))
    }

    /// CloudKit also matches the address and contact names; those are not
    /// name results.
    func testAMatchOnlyInTheAddressIsDropped() {
        let atFranklin = event("Rise Of The Knights", address: "Franklin Senior High School, Franklin, PA")
        XCTAssertFalse(EventSearch.nameMatches(atFranklin, query: "franklin"))
    }

    func testTheLastWordMatchesAsAPrefix() {
        XCTAssertTrue(EventSearch.nameMatches(event("Rise Of The Knights"), query: "rise knig"))
        XCTAssertFalse(EventSearch.nameMatches(event("Rise Of The Knights"), query: "ris knights"))
    }
}
