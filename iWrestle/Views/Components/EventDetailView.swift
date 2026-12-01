//
//  EventDetailView.swift
//  iWrestle
//
//  Created by Brock Zacherl on 12/12/25.
//

import SwiftUI
import MapKit
import StoreKit

struct EventDetailView: View {
    @Environment(\.openURL) private var openURL
    @Environment(\.requestReview) private var requestReview
    @Environment(LocationManager.self) private var lm
    @Environment(CloudKitManager.self) private var ck
    @Environment(LogoManager.self) private var logos
    @AppStorage("eventDetailViewCount") private var eventDetailViewCount = 0
    @AppStorage("lastReviewRequestDate") private var lastReviewRequestDate = Date.distantPast.timeIntervalSince1970
    let event: Event

    @State private var sharePayload: SharePayload?
    @State private var isPreparingShare = false
    /// Set to push the flyer. List queries leave the flyer out, so it is
    /// fetched on the first tap.
    @State private var flyerURL: URL?
    @State private var isLoadingFlyer = false
    @State private var flyerFailed = false

    private var parts: AddressParts { AddressParts(event.address) }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                BackButton()
                Spacer()
                Button(action: prepareShare) {
                    IconButtonLabel(icon: .share, size: 38, iconSize: 16)
                        .overlay { if isPreparingShare { GoldSpinner(size: 16) } }
                }
                .buttonStyle(PressableButtonStyle())
                .disabled(isPreparingShare)
                .accessibilityLabel("Share event")
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.top, 6)
            .padding(.bottom, 8)

            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    header
                    ChipFlow(spacing: 6) {
                        ForEach(event.ageGroups, id: \.self) { AgePill(text: $0) }
                    }
                    switch event.primaryLink {
                    case .register(let url):
                        PrimaryGoldButton(title: "Register for this event", icon: .arrowUpRight) {
                            openURL(url)
                        }
                    case .eventPage(let url):
                        SecondaryButton(title: "View event page", icon: .arrowUpRight, fillsWidth: true) {
                            openURL(url)
                        }
                    case nil:
                        EmptyView()
                    }
                    flyerCard
                    whenAndWhere
                    contact
                    // Below everything about the event, so it never competes
                    // with Register or Maps.
                    PromoSlot(campaign: .detail)
                        .padding(.top, 8)
                }
                .padding(.horizontal, Theme.gutter)
                .padding(.top, 8)
                .padding(.bottom, 44)
            }
            .scrollIndicators(.hidden)
        }
        .canvas()
        .toolbar(.hidden, for: .navigationBar)
        .enableSwipeBack()
        .sheet(item: $sharePayload) { payload in
            ActivityShareSheet(items: payload.items)
                .presentationDetents([.medium, .large])
        }
        .navigationDestination(item: $flyerURL) { PDFQuickLookView(url: $0) }
        .onAppear { requestReviewIfAppropriate() }
    }

    // MARK: - Sections

    private var header: some View {
        HStack(spacing: 14) {
            EventLogoView(event: event, name: event.name, size: 64,
                          radius: Theme.Radius.tile64, font: .monoTile18)
            VStack(alignment: .leading, spacing: 5) {
                Eyebrow("\(event.typeTitle) · \(event.date.shortDayLabel)", size: 10)
                Text(event.name)
                    .font(.detailTitle)
                    .tracked(-0.02, 23)
                    .foregroundStyle(Theme.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var flyerCard: some View {
        Button(action: openFlyer) {
            RowSurface {
                CardRow(icon: .fileText, label: "Event flyer") {
                    if isLoadingFlyer {
                        GoldSpinner(size: 14)
                    } else {
                        Text(flyerFailed ? "RETRY" : "PDF")
                            .font(.monoTag)
                            .foregroundStyle(flyerFailed ? Theme.danger : Theme.textTertiary)
                        Chevron()
                    }
                }
            }
        }
        .buttonStyle(SurfaceButtonStyle(scale: 1))
        .disabled(isLoadingFlyer)
        .cardContainer()
    }

    private var whenAndWhere: some View {
        VStack(alignment: .leading, spacing: 9) {
            SectionLabel("When & where")
            VStack(spacing: 0) {
                MiniMapStrip(coordinate: event.location.coordinate)
                    .frame(height: 110)
                CardRow(icon: .calendar, iconSize: 16, label: event.date.longDateLabel, labelFont: .body13_5) {
                    EmptyView()
                }
                HairlineDivider()
                HStack(spacing: 12) {
                    LucideIcon(.mapPin, size: 16)
                        .foregroundStyle(Theme.textTertiary)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(parts.venue)
                            .font(.body13_5)
                            .foregroundStyle(Theme.textPrimary)
                            .lineLimit(2)
                        Text(distanceLine)
                            .font(.caption11_5)
                            .foregroundStyle(Theme.textTertiary)
                            .lineLimit(1)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    Button(action: openInMaps) {
                        HStack(spacing: 5) {
                            LucideIcon(.navigation, size: 13, strokeWidth: 2)
                            Text("Maps").font(.body12Medium)
                        }
                        .foregroundStyle(Theme.gold)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(PressableButtonStyle())
                    .accessibilityLabel("Open in Maps")
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 13)
            }
            .cardContainer()
        }
    }

    private var contact: some View {
        VStack(alignment: .leading, spacing: 9) {
            SectionLabel("Contact")
            VStack(spacing: 0) {
                HStack(spacing: 12) {
                    Text(event.contactInitials)
                        .font(.caption11_5Medium)
                        .foregroundStyle(Theme.textSecondary)
                        .frame(width: 34, height: 34)
                        .background(Circle().fill(Theme.slate800))
                    Text(event.contactName)
                        .font(.body14)
                        .foregroundStyle(Theme.textPrimary)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Text("ORGANIZER")
                        .font(.monoTag)
                        .foregroundStyle(Theme.textTertiary)
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 13)

                HairlineDivider()
                ContactRow(icon: .mail, text: event.eventContactEmail,
                           url: .mailto(event.eventContactEmail,
                                        subject: "Question about \(event.name)"))

                if !event.eventContactPhone.isEmpty {
                    HairlineDivider()
                    let digits = event.eventContactPhone.filter { $0.isNumber || $0 == "+" }
                    ContactRow(icon: .phone, text: event.eventContactPhone,
                               url: URL(string: "tel:\(digits)"))
                }
            }
            .cardContainer()
        }
    }

    private var distanceLine: String {
        if let miles = event.miles(from: lm.userLocation) {
            return parts.city.isEmpty ? "\(miles) mi away" : "\(parts.city) · \(miles) mi away"
        }
        return parts.city
    }

    // MARK: - Actions

    /// Renders the flyer and opens the share sheet with it, and nothing else.
    /// The PDF already carries the event's details and a tappable App Store
    /// link in its footer, so sending a separate link would only make the
    /// message read as an ad for the app.
    ///
    /// Rendering fails only if the temp directory or the PDF context cannot be
    /// created, and there is nothing worth sharing without it, so the sheet
    /// simply does not open.
    private func prepareShare() {
        guard !isPreparingShare else { return }
        isPreparingShare = true
        defer { isPreparingShare = false }

        guard let pdf = EventPDFExporter.makePDF(for: event, logoURL: logos.url(for: event)) else { return }
        sharePayload = SharePayload(items: [ShareURLItem(url: pdf, subject: event.name)])
    }

    private func openFlyer() {
        if let flyer = event.flyer {
            flyerURL = flyer
            return
        }
        isLoadingFlyer = true
        flyerFailed = false
        Task {
            defer { isLoadingFlyer = false }
            do {
                if let url = try await ck.fetchFlyer(for: event.id) {
                    flyerURL = url
                } else {
                    flyerFailed = true
                }
            } catch {
                flyerFailed = true
            }
        }
    }

    private func openInMaps() {
        let item = MKMapItem(location: event.location,
                             address: MKAddress(fullAddress: event.address, shortAddress: nil))
        item.name = event.name
        item.openInMaps()
    }

    private func requestReviewIfAppropriate() {
        eventDetailViewCount += 1
        let thirtyDaysAgo = Date().addingTimeInterval(-30 * 24 * 60 * 60).timeIntervalSince1970
        guard eventDetailViewCount >= 3, lastReviewRequestDate < thirtyDaysAgo else { return }
        lastReviewRequestDate = Date().timeIntervalSince1970
        eventDetailViewCount = 0
        requestReview()
    }
}

/// Gold, tappable email / phone row.
struct ContactRow: View {
    let icon: Lucide
    let text: String
    let url: URL?

    var body: some View {
        Group {
            if let url {
                Link(destination: url) { label }
                    .buttonStyle(SurfaceButtonStyle(scale: 1))
            } else {
                label
            }
        }
    }

    private var label: some View {
        RowSurface {
            HStack(spacing: 12) {
                LucideIcon(icon, size: 15)
                    .foregroundStyle(Theme.textTertiary)
                Text(text)
                    .font(.body13)
                    .foregroundStyle(Theme.gold)
                    .lineLimit(1)
                    .truncationMode(.middle)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 12)
            .contentShape(Rectangle())
        }
    }
}

/// Non-interactive dark map strip with a gold pin at the event.
struct MiniMapStrip: View {
    let coordinate: CLLocationCoordinate2D

    var body: some View {
        Map(initialPosition: .region(MKCoordinateRegion(center: coordinate,
                                                        latitudinalMeters: 1600,
                                                        longitudinalMeters: 1600)),
            interactionModes: []) {
            Annotation("", coordinate: coordinate, anchor: .bottom) {
                VStack(spacing: 0) {
                    LucideIcon(.mapPin, size: 14, strokeWidth: 2)
                        .foregroundStyle(Theme.onAccent)
                        .frame(width: 30, height: 30)
                        .background(Circle().fill(Theme.gold))
                    Rectangle().fill(Theme.gold600).frame(width: 2, height: 7)
                }
            }
            .annotationTitles(.hidden)
        }
        .mapStyle(.standard(elevation: .flat, emphasis: .muted, pointsOfInterest: .excludingAll, showsTraffic: false))
        .mapControlVisibility(.hidden)
        .saturation(0.25)
        .brightness(-0.04)
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}
