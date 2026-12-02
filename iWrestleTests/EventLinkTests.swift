//
//  EventLinkTests.swift
//  iWrestleTests
//

import XCTest
import CloudKit
@testable import iWrestle

final class EventLinkTests: XCTestCase {

    private let page = "https://www.flowrestling.org/nextgen/events/1/information"

    private func event(registration: String? = nil, eventPage: String? = nil) throws -> Event {
        let record = TestRecords.event()
        record[Event.Field.registration] = registration
        record[Event.Field.eventPage] = eventPage
        return try XCTUnwrap(Event(safeRecord: record))
    }

    func testEventPageDecodesAndIsOptional() throws {
        XCTAssertEqual(try event(eventPage: page).eventPage, page)
        XCTAssertNil(try event().eventPage)
    }

    func testListQueriesFetchTheEventPage() {
        XCTAssertTrue(Event.Field.listKeys.contains(Event.Field.eventPage))
    }

    func testRegistrationWinsOverTheEventPage() throws {
        let link = try event(registration: "https://example.com/r", eventPage: page).primaryLink
        XCTAssertEqual(link, .register(try XCTUnwrap(URL(string: "https://example.com/r"))))
    }

    func testEventPageIsTheFallback() throws {
        let expected = Event.PrimaryLink.eventPage(try XCTUnwrap(URL(string: page)))
        XCTAssertEqual(try event(eventPage: page).primaryLink, expected)
        XCTAssertEqual(try event(registration: "  ", eventPage: page).primaryLink, expected)
        XCTAssertEqual(try event(registration: "javascript:alert(1)", eventPage: page).primaryLink, expected)
    }

    func testNoLinkShowsNothing() throws {
        XCTAssertNil(try event().primaryLink)
        XCTAssertNil(try event(registration: "", eventPage: " ").primaryLink)
    }

    func testTextThatIsNotALinkIsIgnored() throws {
        for text in ["TBD", "coach@club.com", "see flyer"] {
            XCTAssertNil(try event(registration: text).primaryLink, text)
        }
    }

    /// Organizers type links with stray spaces and no scheme.
    func testATypedLinkIsTrimmedAndGivenAScheme() throws {
        XCTAssertEqual(try event(registration: " example.com/signup \n").primaryLink,
                       .register(try XCTUnwrap(URL(string: "https://example.com/signup"))))
    }
}
