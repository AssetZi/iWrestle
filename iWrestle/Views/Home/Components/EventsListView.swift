//
//  EventsListView.swift
//  iWrestle
//
//  Created by Brock Zacherl on 12/17/25.
//

import SwiftUI
import MapKit

struct EventsListView: View {
    /// Sorted and grouped by HomeView when the events load, so a redraw
    /// here (a promo icon arriving, say) does not re-sort the list.
    let list: EventList
    let userLocation: CLLocation?
    /// Upcoming saves, soonest first, from the snapshot kept on the phone.
    var saved: [SavedEvent] = []
    /// The save being fetched to open.
    var openingSaved: String? = nil
    var onOpenSaved: (SavedEvent) -> Void = { _ in }

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 18) {
                if !saved.isEmpty {
                    SavedSection(saved: saved, openingSaved: openingSaved, onOpen: onOpenSaved)
                        .entrance()
                }

                if let hero = list.hero {
                    NavigationLink(value: AppRoute.eventDetail(hero)) {
                        HeroEventCard(event: hero, userLocation: userLocation)
                    }
                    .buttonStyle(PressableButtonStyle(scale: 0.98))
                    .entrance()
                }

                // A single event is all hero and no day groups.
                if list.groups.isEmpty { promo }

                ForEach(Array(list.groups.enumerated()), id: \.element.day) { index, group in
                    VStack(alignment: .leading, spacing: 9) {
                        SectionLabel(group.day.groupLabel)
                        ForEach(group.events) { event in
                            NavigationLink(value: AppRoute.eventDetail(event)) {
                                EventCell(event: event, userLocation: userLocation)
                            }
                            .buttonStyle(SurfaceButtonStyle())
                        }
                    }
                    .entrance(delay: Double(min(index, 4)) * 0.04)

                    // After the first day's events, so it is seen without
                    // scrolling to the end of a long list.
                    if index == 0 { promo }
                }
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.top, 6)
            .padding(.bottom, 24)
        }
        .scrollIndicators(.hidden)
    }

    private var promo: some View {
        PromoSlot(campaign: .list)
            .padding(.top, 6)
            .entrance(delay: 0.2)
    }
}

/// The "Saved" heading and a row per upcoming save. Shown above the Home
/// list, and above "No events found" so saves never depend on the feed.
struct SavedSection: View {
    let saved: [SavedEvent]
    let openingSaved: String?
    let onOpen: (SavedEvent) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 9) {
            SectionLabel("Saved")
            ForEach(saved) { event in
                Button { onOpen(event) } label: {
                    SavedEventCell(event: event, isOpening: openingSaved == event.recordName)
                }
                .buttonStyle(SurfaceButtonStyle())
                .disabled(openingSaved != nil)
            }
        }
    }
}

/// A saved event, drawn from its snapshot: name, "type · date", and
/// venue and city. No logo, so it never waits on a download.
struct SavedEventCell: View {
    @Environment(\.isPressed) private var isPressed
    let event: SavedEvent
    let isOpening: Bool

    var body: some View {
        HStack(spacing: 13) {
            LucideIcon(.bookmark, size: 18, strokeWidth: 2)
                .foregroundStyle(Theme.gold)
                .frame(width: 40, height: 40)
                .background(RoundedRectangle(cornerRadius: Theme.Radius.tile44, style: .continuous)
                    .fill(Theme.slate900))

            VStack(alignment: .leading, spacing: 3) {
                Text(event.name)
                    .font(.cardTitle)
                    .tracked(-0.01, 15)
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(1)
                Text("\(event.type) · \(event.date.shortDayLabel)")
                    .font(.body12)
                    .foregroundStyle(Theme.textSecondary)
                    .lineLimit(1)
                if !event.shortAddress.isEmpty {
                    Text(event.shortAddress)
                        .font(.caption11)
                        .foregroundStyle(Theme.textTertiary)
                        .lineLimit(1)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            if isOpening { GoldSpinner(size: 14) } else { Chevron() }
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 12)
        .background(isPressed ? Theme.slate900 : Theme.slate950)
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.card, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: Theme.Radius.card, style: .continuous)
                .strokeBorder(Theme.borderSubtle, lineWidth: 1)
        )
        .contentShape(RoundedRectangle(cornerRadius: Theme.Radius.card, style: .continuous))
        .accessibilityElement(children: .combine)
    }
}

/// "Next up" — the earliest upcoming event as a full-width gold card.
struct HeroEventCard: View {
    let event: Event
    let userLocation: CLLocation?

    var body: some View {
        let parts = AddressParts(event.address)
        GoldFeatureCard {
            VStack(alignment: .leading, spacing: 10) {
                HStack(alignment: .top, spacing: 12) {
                    VStack(alignment: .leading, spacing: 10) {
                        Eyebrow("Next up · \(event.date.shortDayLabel)", color: Theme.inkOnGold62, size: 10, weight: .semibold)
                        Text(event.name)
                            .font(.heroTitle)
                            .tracked(-0.02, 24)
                            .lineLimit(2)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)

                    VStack(alignment: .trailing, spacing: 6) {
                        EventLogoView(event: event, name: event.name, size: 44,
                                      radius: Theme.Radius.tile44, font: .monoTile13,
                                      borderColor: Theme.slate950.opacity(0.14))
                        if let miles = event.miles(from: userLocation) {
                            Text("\(miles) MI")
                                .font(.distance)
                                .foregroundStyle(Theme.inkOnGold62)
                        }
                    }
                }
                Text(parts.city.isEmpty ? parts.venue : "\(parts.venue) · \(parts.city)")
                    .font(.body12_5)
                    .foregroundStyle(Theme.inkOnGold72)
                    .lineLimit(1)
                HStack(spacing: 6) {
                    ChipFlow(spacing: 6) {
                        ForEach(event.ageGroups, id: \.self) { AgePill(text: $0, onGold: true) }
                    }
                    Spacer(minLength: 8)
                    LucideIcon(.chevronRight, size: 16, strokeWidth: 2)
                        .foregroundStyle(Theme.inkOnGold70)
                }
            }
        }
        .contentShape(RoundedRectangle(cornerRadius: Theme.Radius.feature, style: .continuous))
    }
}
