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

    /// Lowercased, accent-free words, the way CloudKit tokenizes.
    static func words(in text: String) -> [String] {
        text.folding(options: [.caseInsensitive, .diacriticInsensitive], locale: nil)
            .lowercased()
            .split { !$0.isLetter && !$0.isNumber }
            .map(String.init)
    }

    /// The words CloudKit is asked for. Its tokens match whole words only,
    /// so with two or more words the last one, which may still be half
    /// typed, is left to `nameMatches`. A single word has to go as is.
    static func tokens(for query: String) -> String {
        let all = words(in: query)
        return (all.count > 1 ? all.dropLast() : all[...]).joined(separator: " ")
    }

    /// The finished words as tokens, case- and accent-insensitive, from
    /// `start` on.
    static func predicates(for query: String, from start: Date) -> [NSPredicate] {
        [
            NSPredicate(format: "ALL tokenize(%@, 'Cdl') IN allTokens", tokens(for: query)),
            NSPredicate(format: "date >= %@", start as NSDate),
        ]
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
