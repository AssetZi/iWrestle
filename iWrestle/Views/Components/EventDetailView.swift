//
//  EventDetailView.swift
//  iWrestle
//
//  Created by Brock Zacherl on 12/12/25.
//

import SwiftUI
import MapKit
import StoreKit
import CloudKit

struct EventDetailView: View {
    @Environment(\.openURL) private var openURL
    @Environment(\.requestReview) private var requestReview
    @Environment(\.scenePhase) private var scenePhase
    @Environment(LocationManager.self) private var lm
    @Environment(CloudKitManager.self) private var ck
    @Environment(LogoManager.self) private var logos
    @Environment(SavedEvents.self) private var saved
    @Environment(NotificationManager.self) private var nm
    @AppStorage("lastReviewRequestDate") private var lastReviewRequestDate = Date.distantPast.timeIntervalSince1970
    let event: Event
    /// Opened from the night-before reminder: the promo slot shows the
    /// reminder app instead of the session's.
    var fromReminder = false

    @State private var sharePayload: SharePayload?
    @State private var isPreparingShare = false
    /// Set to push the flyer. List queries leave the flyer out, so it is
    /// fetched on the first tap.
    @State private var flyerURL: URL?
    @State private var isLoadingFlyer = false
    @State private var flyerFailed = false
    /// Shown under the header after a save made with notifications off.
    @State private var showNotificationsHint = false
    /// Set by a Register tap that left the app; the rating request waits
    /// for the family to come back.
    @State private var leftToRegister = false
    /// Set by a save that may be followed by the rating request.
    @State private var askAfterSave = false

    private var parts: AddressParts { AddressParts(event.address) }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                BackButton()
                Spacer()
                SaveToggle(isSaved: isSaved, action: toggleSave)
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
                    if showNotificationsHint && isSaved { notificationsHint }
                    ChipFlow(spacing: 6) {
                        ForEach(event.ageGroups, id: \.self) { AgePill(text: $0) }
                    }
                    switch event.primaryLink {
                    case .register(let url):
                        PrimaryGoldButton(title: "Register for this event", icon: .arrowUpRight) {
                            openURL(url) { leftToRegister = $0 }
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
                    Group {
                        if fromReminder {
                            ReminderPromoSlot()
                        } else {
                            PromoSlot(campaign: .detail)
                        }
                    }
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
        .onChange(of: scenePhase) { _, phase in
            // Leaving the app drops a pending ask after a save.
            if phase != .active { askAfterSave = false }
            guard phase == .active, leftToRegister else { return }
            leftToRegister = false
            requestReviewIfDue()
        }
        // Tied to the screen, so backing out before the delay ends drops the ask.
        .task(id: askAfterSave) {
            guard askAfterSave else { return }
            do {
                try await Task.sleep(for: ReviewPrompt.delayAfterSave)
            } catch {
                // Backed out, unsaved, left the app or opened the flyer.
                // Dropped, not put off.
                askAfterSave = false
                return
            }
            askAfterSave = false
            // Not under the share sheet, where nobody would see it.
            guard isSaved, sharePayload == nil else { return }
            requestReviewIfDue()
        }
        .onAppear {
            // The organizer may have moved the date since it was saved.
            saved.refresh(SavedEvent(event))
        }
    }

    // MARK: - Sections

    private var isSaved: Bool { saved.isSaved(event.id.recordName) }

    private var notificationsHint: some View {
        Button(action: nm.openAppSettings) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                LucideIcon(.bell, size: 13)
                    .foregroundStyle(Theme.gold)
                Text("Saved. Turn on notifications to get a reminder the night before.")
                    .font(.body12)
                    .foregroundStyle(Theme.textSecondary)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 11)
            .contentShape(Rectangle())
        }
        .buttonStyle(SurfaceButtonStyle(scale: 1))
        .cardContainer()
        .accessibilityHint("Opens Settings")
        .transition(.opacity)
    }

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

    /// Saves never wait on the network or the permission answer. The first
    /// save shows the notification sheet if the family hasn't answered it
    /// yet, including when launch granted notifications only quietly.
    private func toggleSave() {
        let recordName = event.id.recordName
        if isSaved {
            saved.unsave(recordName: recordName)
            showNotificationsHint = false
            askAfterSave = false
            return
        }
        let snapshot = SavedEvent(event)
        Task {
            var status = await nm.authorizationStatus()
            let askedPermission = NotificationManager.asksOnSave(status)
            if askedPermission {
                await nm.requestPermission()
                status = await nm.authorizationStatus()
            }
            // The permission sheet takes a moment; save once, after it.
            guard !saved.isSaved(recordName) else { return }
            withAnimation(Motion.normal) {
                saved.save(snapshot)
                showNotificationsHint = !NotificationManager.isAuthorized(status)
            }
            askAfterSave = ReviewPrompt.followsSave(
                askedPermission: askedPermission,
                notificationsOn: NotificationManager.isAuthorized(status))
        }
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
        let item = MKMapItem.place(at: event.location, address: event.address)
        item.name = event.name
        item.openInMaps()
    }

    private func requestReviewIfDue() {
        guard ReviewPrompt.isDue(lastAsked: lastReviewRequestDate) else { return }
        lastReviewRequestDate = Date().timeIntervalSince1970
        requestReview()
    }
}

/// "Save" / "Saved" pill in the detail header. Gold once saved.
private struct SaveToggle: View {
    let isSaved: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 6) {
                LucideIcon(.bookmark, size: 14, strokeWidth: isSaved ? 2.25 : 1.75)
                Text(isSaved ? "Saved" : "Save")
                    .font(.body12Medium)
            }
            .foregroundStyle(isSaved ? Theme.onAccent : Theme.textSecondary)
            .padding(.horizontal, 13)
            .frame(height: 38)
            .background(Capsule().fill(isSaved ? Theme.gold : Theme.slate950))
            .overlay(Capsule().strokeBorder(isSaved ? .clear : Theme.borderSubtle, lineWidth: 1))
            .contentShape(Capsule())
        }
        .buttonStyle(PressableButtonStyle())
        .sensoryFeedback(.selection, trigger: isSaved)
        .accessibilityLabel(isSaved ? "Saved" : "Save event")
        .accessibilityHint(isSaved ? "Removes it and its reminder" : "Reminds you the night before")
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
