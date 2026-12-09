//
//  LocationManager.swift
//  iWrestle
//
//  Created by Brock Zacherl on 12/4/25.
//

import Foundation
import SwiftUI
import CoreLocation
import MapKit
import Observation

@Observable
class LocationManager: NSObject, CLLocationManagerDelegate {
    var isPermissionDenied: Bool?
    /// Location is off by parental controls or device management, which the
    /// family can't change in Settings. Counts as denied for the home feed;
    /// the Add Event map still works without a fix, so it doesn't block.
    var isRestricted = false
    // map properties
    var currentRegion: MKCoordinateRegion?
    var position: MapCameraPosition = .automatic
    var userCoordinates: CLLocationCoordinate2D?
    var userLocation: CLLocation?
    /// "Clarion, PA" — reverse-geocoded once per location fix for the home
    /// header. Nil until the lookup completes or when it fails.
    var userCity: String?
    /// The state a family picked because location is off. The home feed
    /// searches from its centre whenever there is no live fix. Kept apart
    /// from the last known location; the weekly digest counts from it only
    /// when there is no location to count from.
    var chosenState: USState? = LocationManager.storedChosenState {
        didSet { UserDefaults.standard.set(chosenState?.code, forKey: Self.chosenStateKey) }
    }

    // search properties
    var searchText: String = ""
    
    var searchResults: [MKMapItem] = []
    var selectedResult: MKMapItem?  
    var showSearchResults: Bool = false
    var isSeaching: Bool = false
    
    private var manager: CLLocationManager = .init()
    override init() {
        super.init()
        manager.delegate = self
        // Events are searched by the hundreds of miles and shown in whole
        // miles, so there is no use for the best fix GPS can give, which is
        // what the default asks for.
        manager.desiredAccuracy = kCLLocationAccuracyHundredMeters
    }
    
    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        let status = manager.authorizationStatus
        guard status != .notDetermined else { return }
        
        let denied = Self.isDenied(status)
        UserDefaults.standard.set(denied, forKey: Self.deniedKey)
        isRestricted = status == .restricted
        if denied {
            // A fix from before location was turned off is no longer live.
            // Cleared first, so the home feed's reload on denial sees none
            // and falls back to the picked state.
            userLocation = nil
            userCoordinates = nil
            userCity = nil
        }
        isPermissionDenied = denied
        if !denied {
            // fetch location
            manager.startUpdatingLocation()
        }
    }
    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let coordinates = locations.first?.coordinate else { return }
        
        if userLocation == nil { LaunchTiming.mark("first location fix") }
        //updating user cordinates
        userCoordinates = coordinates
        userLocation = locations.first
        if let location = locations.first { Self.store(lastKnown: location) }
        let region = MKCoordinateRegion(center: coordinates, latitudinalMeters: 1000, longitudinalMeters: 1000)
        position = .region(region)
        
        // stopping updates
        manager.stopUpdatingLocation()
        Task { await reverseGeocodeCity(locations.first) }
    }

    // MARK: - Last known location

    nonisolated private static let lastLatitudeKey = "lastKnownLocation.latitude"
    nonisolated private static let lastLongitudeKey = "lastKnownLocation.longitude"

    /// Saved so background work (the weekly digest refresh) has a location
    /// without waiting on CoreLocation, which it cannot do in the background.
    /// Nonisolated to match `lastKnownLocation`; only UserDefaults is touched.
    nonisolated static func store(lastKnown location: CLLocation) {
        let defaults = UserDefaults.standard
        defaults.set(location.coordinate.latitude, forKey: lastLatitudeKey)
        defaults.set(location.coordinate.longitude, forKey: lastLongitudeKey)
    }

    /// The most recent fix from any earlier session, or nil if none was saved.
    /// Nonisolated because the background refresh reads it off the main
    /// actor; UserDefaults is thread-safe.
    nonisolated static var lastKnownLocation: CLLocation? {
        let defaults = UserDefaults.standard
        guard
            let latitude = defaults.object(forKey: lastLatitudeKey) as? Double,
            let longitude = defaults.object(forKey: lastLongitudeKey) as? Double
        else { return nil }
        return CLLocation(latitude: latitude, longitude: longitude)
    }

    /// Restricted (parental controls, device management) can't be changed
    /// in the app's settings either, so it gets the same path as denied.
    nonisolated static func isDenied(_ status: CLAuthorizationStatus) -> Bool {
        status == .denied || status == .restricted
    }

    nonisolated private static let deniedKey = "location.denied"

    /// Whether location was denied when the app last ran, for the background
    /// refresh, which can't ask CoreLocation. Nonisolated like
    /// `lastKnownLocation`.
    nonisolated static var storedIsDenied: Bool {
        UserDefaults.standard.bool(forKey: deniedKey)
    }

    // MARK: - Chosen state

    nonisolated private static let chosenStateKey = "chosenState.code"

    /// The picked state as saved. Nonisolated so the background refresh can
    /// read it off the main actor.
    nonisolated static var storedChosenState: USState? {
        UserDefaults.standard.string(forKey: chosenStateKey).flatMap { USState(code: $0) }
    }

    /// Resolves the user's city for the "Events near {city}." title.
    func reverseGeocodeCity(_ location: CLLocation?) async {
        // A failed lookup leaves the last city in place.
        guard let location, let city = await CityLookup.city(for: location) else { return }
        await MainActor.run {
            // Location may have been turned off while the lookup ran.
            if isPermissionDenied != true { userCity = city }
        }
    }
    func locationManager(_ manager: CLLocationManager, didFailWithError error: any Error) {
        /// handle errors
    }
    
    
    /// Additional Helper methods
    func requestUserLocaiton(){
        manager.requestWhenInUseAuthorization()
    }
    func searchForPlaces() {
        guard let currentRegion else { return }
        Task { @MainActor in
            isSeaching = true
            
            let request = MKLocalSearch.Request()
            request.region = currentRegion
            request.naturalLanguageQuery = searchText
            let search = MKLocalSearch(request: request)
            guard let response = try? await search.start() else {
                isSeaching = false
                return
            }
            
            searchResults = response.mapItems
            isSeaching = false
        }
    }
    func clearSearch() {
        searchText = ""
        searchResults = []
        
    }
    
    func updateMapPosition(_ mapItem: MKMapItem) {
        let coordinates = mapItem.coordinate
        let region = MKCoordinateRegion(center: coordinates, latitudinalMeters: 1000, longitudinalMeters: 1000)
        position = .region(region)
        selectedResult = mapItem
        showSearchResults = false
    }
    
    func loadPOIs() async {
        
        guard let currentRegion = currentRegion else { return }
//        guard let coordinates = userCoordinates else { return }
        let request = MKLocalPointsOfInterestRequest(coordinateRegion: currentRegion)
//        let reqestTwo = MKLocalPointsOfInterestRequest(center: coordinates, radius: 800)
        
        let search = MKLocalSearch(request: request)
        if let response = try? await search.start() {
            // A newer camera change already superseded this load; dropping the
            // response keeps a slow earlier search from overwriting a newer one.
            if Task.isCancelled { return }
            await MainActor.run {

                // clear all other results
                searchResults = response.mapItems
            }
        }
    }
}
