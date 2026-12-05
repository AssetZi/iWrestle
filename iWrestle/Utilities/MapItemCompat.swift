//
//  MapItemCompat.swift
//  iWrestle
//
//  iOS 26 moved a map item's address and coordinate off `placemark` and
//  reverse geocoding off `CLGeocoder`. These wrap both, so the app runs on
//  iOS 17 and 18 as well. Delete the fallbacks when the deployment target
//  reaches 26.
//

import Contacts
import CoreLocation
import MapKit

extension MKMapItem {
    var coordinate: CLLocationCoordinate2D {
        if #available(iOS 26, *) {
            location.coordinate
        } else {
            placemark.coordinate
        }
    }

    /// The one-line address, or nil when the place has none.
    var fullAddress: String? {
        if #available(iOS 26, *) {
            return address?.fullAddress
        }
        return Self.oneLine(placemark.title)
    }

    /// A placemark title pads the ZIP with two spaces ("PA  16214"). This
    /// leaves single spaces, and nil when nothing is left.
    nonisolated static func oneLine(_ text: String?) -> String? {
        let words = (text ?? "").split(whereSeparator: \.isWhitespace)
        return words.isEmpty ? nil : words.joined(separator: " ")
    }

    /// A map item for a known coordinate and address, to hand to Maps.
    static func place(at location: CLLocation, address: String) -> MKMapItem {
        if #available(iOS 26, *) {
            MKMapItem(location: location,
                      address: MKAddress(fullAddress: address, shortAddress: nil))
        } else {
            // The whole address rides in the street field, so Maps shows it
            // under the name instead of bare coordinates.
            MKMapItem(placemark: MKPlacemark(coordinate: location.coordinate,
                                             addressDictionary: [CNPostalAddressStreetKey: address]))
        }
    }
}

enum CityLookup {
    /// "Clarion, PA" for a location, or nil when the lookup fails.
    static func city(for location: CLLocation) async -> String? {
        if #available(iOS 26, *) {
            guard let request = MKReverseGeocodingRequest(location: location),
                  let item = try? await request.mapItems.first else { return nil }
            return item.addressRepresentations?.cityWithContext ?? item.address?.shortAddress
        }
        guard let placemark = try? await CLGeocoder().reverseGeocodeLocation(location).first else { return nil }
        return cityLine(locality: placemark.locality, region: placemark.administrativeArea)
    }

    /// Joins the parts that exist: "Clarion, PA", "Clarion", "PA", or nil.
    nonisolated static func cityLine(locality: String?, region: String?) -> String? {
        let parts = [locality, region].compactMap { $0 }.filter { !$0.isEmpty }
        return parts.isEmpty ? nil : parts.joined(separator: ", ")
    }
}
