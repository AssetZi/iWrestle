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
    /// Bumped by Try again so the same text searches again.
    @State private var attempt = 0
    @State private var phase: Phase = .idle
    @FocusState private var fieldFocused: Bool

    enum Phase: Equatable {
        case idle
        case searching
        case results([Event])
        case empty(String)
        case failed
    }

    private struct SearchKey: Equatable {
        let text: String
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
        .onAppear { fieldFocused = true }
        // Restarts, and so cancels, on every keystroke.
        .task(id: SearchKey(text: text, attempt: attempt)) { await search() }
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
            message("Type at least two letters of the event's name.")
        case .searching:
            GoldSpinner(size: 20)
        case .results(let events):
            results(events)
        case .empty(let query):
            message("No upcoming events with \"\(query)\" in the name. Search matches whole words.")
        case .failed:
            VStack(spacing: 14) {
                message("Couldn't search. Check your connection and try again.")
                SecondaryButton(title: "Try again") { attempt += 1 }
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

    private func results(_ events: [Event]) -> some View {
        let calendar = Calendar.current
        let days = Dictionary(grouping: events) { calendar.startOfDay(for: $0.date) }
            .sorted { $0.key < $1.key }
        return ScrollView {
            LazyVStack(alignment: .leading, spacing: 18) {
                ForEach(days, id: \.key) { day, events in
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
        do { try await Task.sleep(for: EventSearch.debounce) } catch { return }
        if case .results = phase {} else { phase = .searching }

        let found: [Event]
        do {
            found = try await fetch(query)
        } catch {
            guard !Task.isCancelled else { return }
            phase = .failed
            return
        }
        guard !Task.isCancelled else { return }
        phase = found.isEmpty ? .empty(query) : .results(found)
        await logos.load(found)
    }

    private func fetch(_ query: String) async throws -> [Event] {
        let today = Calendar.current.startOfDay(for: .now)
        #if DEBUG
        if MockEvents.isEnabled {
            return MockEvents.nearby.filter { $0.date >= today && EventSearch.nameMatches($0, query: query) }
        }
        #endif
        return try await ck.searchEvents(query: query, from: today)
    }
}
