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
        let predicates = EventSearch.predicates(for: "Knights", from: start)
        XCTAssertEqual(predicates.count, 2)
        XCTAssertEqual(predicates[0].predicateFormat, #"ALL tokenize:using:("Knights", "Cdl") IN allTokens"#)
        XCTAssertTrue(predicates[1].predicateFormat.hasPrefix("date >= "))
    }

    /// CloudKit tokens are whole words: "Rumb" finds nothing. Every word is
    /// tried first; the fallback leaves a half-typed last word to the phone.
    func testEveryWordFirstThenWithoutTheLast() {
        XCTAssertEqual(EventSearch.cloudKitTexts(for: "Rumble"), ["Rumble"])
        // Every word first, so a finished last word narrows the query.
        XCTAssertEqual(EventSearch.cloudKitTexts(for: "Rise of the Knig"), ["Rise of the Knig", "Rise of the"])
        // As typed, so CloudKit's tokenizer decides what an apostrophe does.
        XCTAssertEqual(EventSearch.cloudKitTexts(for: "St. Mary's Duals"), ["St. Mary's Duals", "St. Mary's"])
        XCTAssertTrue(EventSearch.isSingleWord("Rumb"))
        XCTAssertFalse(EventSearch.isSingleWord("River Rumb"))
    }

    func testResultsKeepNameMatchesInOrder() {
        let matches = [event("Rise Of The Knights"),
                       event("Winter Open", address: "Knights Hall, Butler, PA"),
                       event("Knights Duals")]
        XCTAssertEqual(EventSearch.results(from: matches, query: "knights").map(\.name),
                       ["Rise Of The Knights", "Knights Duals"])
    }

    func testApostrophesAreOptional() {
        let marys = event("St. Mary's Duals")
        XCTAssertTrue(EventSearch.nameMatches(marys, query: "st marys"))
        XCTAssertTrue(EventSearch.nameMatches(marys, query: "St Mary\u{2019}s"))
        XCTAssertEqual(EventSearch.words(in: "Mary's"), ["marys"])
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
