//
//  USState.swift
//  iWrestle
//
//  The 50 states and DC, for families who keep location off. The home feed
//  searches from the picked state's geographic centre.
//

import CoreLocation

nonisolated struct USState: Identifiable, Hashable, Sendable {
    let name: String
    /// Two-letter postal code; also what is saved in UserDefaults.
    let code: String
    let latitude: Double
    let longitude: Double

    var id: String { code }

    var center: CLLocation { CLLocation(latitude: latitude, longitude: longitude) }

    init(_ name: String, _ code: String, _ latitude: Double, _ longitude: Double) {
        self.name = name
        self.code = code
        self.latitude = latitude
        self.longitude = longitude
    }

    init?(code: String) {
        guard let state = Self.all.first(where: { $0.code == code }) else { return nil }
        self = state
    }

    /// Sorted by name, which is the order the picker shows.
    static let all: [USState] = [
        USState("Alabama", "AL", 32.79, -86.83),
        USState("Alaska", "AK", 63.83, -152.47),
        USState("Arizona", "AZ", 34.29, -111.66),
        USState("Arkansas", "AR", 34.89, -92.44),
        USState("California", "CA", 37.18, -119.47),
        USState("Colorado", "CO", 38.99, -105.55),
        USState("Connecticut", "CT", 41.62, -72.73),
        USState("Delaware", "DE", 38.99, -75.51),
        USState("District of Columbia", "DC", 38.90, -77.02),
        USState("Florida", "FL", 28.63, -82.45),
        USState("Georgia", "GA", 32.64, -83.44),
        USState("Hawaii", "HI", 20.29, -156.37),
        USState("Idaho", "ID", 44.35, -114.61),
        USState("Illinois", "IL", 40.04, -89.20),
        USState("Indiana", "IN", 39.89, -86.28),
        USState("Iowa", "IA", 42.08, -93.50),
        USState("Kansas", "KS", 38.49, -98.38),
        USState("Kentucky", "KY", 37.53, -85.30),
        USState("Louisiana", "LA", 31.07, -92.00),
        USState("Maine", "ME", 45.37, -69.24),
        USState("Maryland", "MD", 39.06, -76.80),
        USState("Massachusetts", "MA", 42.26, -71.81),
        USState("Michigan", "MI", 44.35, -85.41),
        USState("Minnesota", "MN", 46.28, -94.31),
        USState("Mississippi", "MS", 32.74, -89.67),
        USState("Missouri", "MO", 38.36, -92.46),
        USState("Montana", "MT", 47.05, -109.63),
        USState("Nebraska", "NE", 41.54, -99.80),
        USState("Nevada", "NV", 39.33, -116.63),
        USState("New Hampshire", "NH", 43.68, -71.58),
        USState("New Jersey", "NJ", 40.19, -74.67),
        USState("New Mexico", "NM", 34.41, -106.11),
        USState("New York", "NY", 42.95, -75.53),
        USState("North Carolina", "NC", 35.56, -79.39),
        USState("North Dakota", "ND", 47.45, -100.47),
        USState("Ohio", "OH", 40.29, -82.79),
        USState("Oklahoma", "OK", 35.59, -97.49),
        USState("Oregon", "OR", 43.93, -120.56),
        USState("Pennsylvania", "PA", 40.88, -77.80),
        USState("Rhode Island", "RI", 41.68, -71.56),
        USState("South Carolina", "SC", 33.92, -80.90),
        USState("South Dakota", "SD", 44.44, -100.23),
        USState("Tennessee", "TN", 35.86, -86.35),
        USState("Texas", "TX", 31.48, -99.33),
        USState("Utah", "UT", 39.31, -111.67),
        USState("Vermont", "VT", 44.07, -72.67),
        USState("Virginia", "VA", 37.52, -78.85),
        USState("Washington", "WA", 47.38, -120.45),
        USState("West Virginia", "WV", 38.64, -80.62),
        USState("Wisconsin", "WI", 44.62, -89.99),
        USState("Wyoming", "WY", 42.99, -107.55),
    ]
}
