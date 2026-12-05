//
//  EventSearch.swift
//  iWrestle
//
//  Finding events by name. CloudKit's tokenized search covers every
//  searchable field (address, contact names, type as well as the name),
//  so the query narrows the set and `nameMatches` keeps only events whose
//  name holds every word typed. Pure functions so the rules are testable.
//

import Foundation

nonisolated enum EventSearch {
    static let minimumLength = 2
    /// How many CloudKit matches to read before the name check. Address
    /// and contact matches count against it, so it is larger than a
    /// screen of results.
    static let ceiling = 100
    /// Typing pauses this long before a search goes out.
    static let debounce: Duration = .milliseconds(300)

    /// The text worth searching for: trimmed, inner whitespace collapsed,
    /// at least `minimumLength` characters. Nil otherwise.
    static func query(from text: String) -> String? {
        let collapsed = text.split(whereSeparator: \.isWhitespace).joined(separator: " ")
        // "!!" is two characters but no words, and would fetch every event.
        guard collapsed.count >= minimumLength, !words(in: collapsed).isEmpty else { return nil }
        return collapsed
    }

    /// Lowercased, accent-free words. Apostrophes are dropped rather than
    /// split on, so "Marys" finds "St. Mary's" and either quote matches.
    static func words(in text: String) -> [String] {
        text.folding(options: [.caseInsensitive, .diacriticInsensitive], locale: nil)
            .lowercased()
            .filter { $0 != "'" && $0 != "\u{2019}" }
            .split { !$0.isLetter && !$0.isNumber }
            .map(String.init)
    }

    /// The texts CloudKit is asked for, in order, as typed so its own word
    /// rules apply ("Mary's" stays one word). Its tokens match whole words
    /// only, so every word goes first; if that finds no name, the last word
    /// may be half typed, and the second text leaves it to `nameMatches`.
    static func cloudKitTexts(for query: String) -> [String] {
        let typed = query.split(whereSeparator: \.isWhitespace)
        let all = typed.joined(separator: " ")
        guard typed.count > 1 else { return [all] }
        return [all, typed.dropLast().joined(separator: " ")]
    }

    /// Whether the query is one word, which CloudKit can only match whole.
    static func isSingleWord(_ query: String) -> Bool {
        !query.contains { $0.isWhitespace }
    }

    /// The CloudKit text as tokens, case- and accent-insensitive, from
    /// `start` on.
    static func predicates(for cloudKitText: String, from start: Date) -> [NSPredicate] {
        [
            NSPredicate(format: "ALL tokenize(%@, 'Cdl') IN allTokens", cloudKitText),
            NSPredicate(format: "date >= %@", start as NSDate),
        ]
    }

    /// CloudKit's matches whose name holds every word typed, in date order.
    static func results(from matches: [Event], query: String) -> [Event] {
        matches.filter { nameMatches($0, query: query) }
    }

    /// Every query word is a word of the name; the last may be the start
    /// of one, since it may still be being typed.
    static func nameMatches(_ event: Event, query: String) -> Bool {
        let wanted = words(in: query)
        guard let last = wanted.last else { return false }
        let name = words(in: event.name)
        return wanted.dropLast().allSatisfy(name.contains)
            && name.contains { $0.hasPrefix(last) }
    }
}
