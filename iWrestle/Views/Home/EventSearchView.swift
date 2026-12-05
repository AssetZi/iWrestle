//
//  EventSearchView.swift
//  iWrestle
//
//  Find an upcoming event anywhere by name. Searches as the family types,
//  after a short pause; a newer search cancels the one in flight.
//

import SwiftUI

struct EventSearchView: View {
    @Environment(CloudKitManager.self) private var ck
    @Environment(LocationManager.self) private var lm
    @Environment(LogoManager.self) private var logos

    @State private var text = ""
    /// Bumped by Try again and by the keyboard's Search key, so the text
    /// in the field is searched even if a keystroke didn't restart it.
    @State private var attempt = 0
    @State private var phase: Phase = .idle
    /// CloudKit answers by text for this visit, so a fallback, a return
    /// from a result or a retyped word filters again instead of fetching.
    @State private var fetched: [String: [Event]] = [:]
    @State private var didFocus = false
    @FocusState private var fieldFocused: Bool

    enum Phase {
        case idle
        case searching
        case results(Results)
        /// `capped`: CloudKit's answer hit the ceiling, so a match may exist
        /// past it.
        case empty(query: String, capped: Bool)
        case failed
    }

    /// Matches grouped by day once, when they arrive.
    struct Results {
        let groups: [(day: Date, events: [Event])]
        /// CloudKit hit `EventSearch.ceiling`, so later events may be missing.
        let capped: Bool
    }

    private struct SearchKey: Equatable {
        let query: String?
        let attempt: Int
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 10) {
                BackButton()
                field
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.top, 6)
            .padding(.bottom, 12)

            content
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .canvas()
        .toolbar(.hidden, for: .navigationBar)
        .enableSwipeBack()
        // Only the first time: coming back from a result keeps the list
        // in view instead of raising the keyboard over it.
        .onAppear {
            guard !didFocus else { return }
            didFocus = true
            fieldFocused = true
        }
        // Restarts, and so cancels, whenever the cleaned-up query changes.
        .task(id: SearchKey(query: EventSearch.query(from: text), attempt: attempt)) { await search() }
    }

    private var field: some View {
        HStack(spacing: 10) {
            LucideIcon(.search, size: 16)
                .foregroundStyle(Theme.textTertiary)
            TextField("", text: $text, prompt: Text("Search events by name").foregroundColor(Theme.slate500))
                .font(.body14)
                .foregroundStyle(Theme.textPrimary)
                .textInputAutocapitalization(.words)
                .autocorrectionDisabled()
                .submitLabel(.search)
                .onSubmit { attempt += 1 }
                .focused($fieldFocused)
                .tint(Theme.gold)
            if !text.isEmpty {
                Button { text = "" } label: {
                    LucideIcon(.x, size: 14, strokeWidth: 2)
                        .foregroundStyle(Theme.textTertiary)
                        .frame(width: 24, height: 24)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Clear search")
            }
        }
        .padding(.horizontal, 14)
        .frame(height: 38)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.input, style: .continuous).fill(Theme.slate950))
        .overlay(
            RoundedRectangle(cornerRadius: Theme.Radius.input, style: .continuous)
                .strokeBorder(fieldFocused ? Theme.gold400 : Theme.borderDefault, lineWidth: 1)
        )
        .animation(Motion.fast, value: fieldFocused)
    }

    @ViewBuilder
    private var content: some View {
        switch phase {
        case .idle:
            message("Search by a word in the event's name.")
        case .searching:
            GoldSpinner(size: 20)
        case .results(let results):
            resultsList(results)
        case .empty(let query, let capped):
            if capped {
                message("Too many events mention \"\(query)\" to show them all. Add another word from the name.")
            } else if EventSearch.isSingleWord(query) {
                message("No upcoming event names have the word \"\(query)\". Search matches whole words, so check the spelling or finish the word.")
            } else {
                message("No upcoming events with \"\(query)\" in the name.")
            }
        case .failed:
            VStack(spacing: 14) {
                message("Couldn't search. Check your connection and try again.")
                SecondaryButton(title: "Try again") {
                    fetched = [:]
                    attempt += 1
                }
            }
        }
    }

    private func message(_ copy: String) -> some View {
        Text(copy)
            .font(.body13)
            .foregroundStyle(Theme.textSecondary)
            .multilineTextAlignment(.center)
            .frame(maxWidth: 280)
            .frame(maxHeight: .infinity, alignment: .top)
            .padding(.top, 40)
    }

    private func resultsList(_ results: Results) -> some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 18) {
                ForEach(results.groups, id: \.day) { day, events in
                    VStack(alignment: .leading, spacing: 9) {
                        SectionLabel(day.groupLabel)
                        ForEach(events) { event in
                            NavigationLink(value: AppRoute.eventDetail(event)) {
                                EventCell(event: event, userLocation: lm.userLocation)
                            }
                            .buttonStyle(SurfaceButtonStyle())
                        }
                    }
                }
                if results.capped {
                    Text("Showing the soonest matches. Add another word to narrow it down.")
                        .font(.caption11_5)
                        .foregroundStyle(Theme.textTertiary)
                        .frame(maxWidth: .infinity)
                }
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.bottom, 24)
        }
        .scrollIndicators(.hidden)
        .scrollDismissesKeyboard(.immediately)
    }

    // MARK: - Searching

    private func search() async {
        guard let query = EventSearch.query(from: text) else {
            phase = .idle
            return
        }
        let texts = EventSearch.cloudKitTexts(for: query)
        // One pause per search, not one per CloudKit text.
        if texts.contains(where: { fetched[$0] == nil }) {
            do { try await Task.sleep(for: EventSearch.debounce) } catch { return }
        }
        var found: [Event] = []
        var capped = false
        for cloudKitText in texts {
            let matches: [Event]
            if let cached = fetched[cloudKitText] {
                matches = cached
            } else {
                // No stale results under new text while CloudKit answers.
                phase = .searching
                do {
                    matches = try await fetch(cloudKitText)
                } catch {
                    guard !Task.isCancelled else { return }
                    phase = .failed
                    return
                }
                guard !Task.isCancelled else { return }
                fetched[cloudKitText] = matches
            }
            found = EventSearch.results(from: matches, query: query)
            capped = matches.count >= EventSearch.ceiling
            if !found.isEmpty { break }
        }

        phase = found.isEmpty
            ? .empty(query: query, capped: capped)
            : .results(Results(groups: found.groupedByDay(), capped: capped))
        await logos.load(found)
    }

    private func fetch(_ cloudKitText: String) async throws -> [Event] {
        let today = Calendar.current.startOfDay(for: .now)
        #if DEBUG
        if MockEvents.isEnabled {
            let words = EventSearch.words(in: cloudKitText)
            return MockEvents.nearby.filter { event in
                event.date >= today && words.allSatisfy(EventSearch.words(in: event.name).contains)
            }
        }
        #endif
        return try await ck.searchEvents(cloudKitText: cloudKitText, from: today)
    }
}
