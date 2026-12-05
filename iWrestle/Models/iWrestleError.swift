//
//  iWrestleError.swift
//  iWrestle
//
//  Created by Brock Zacherl on 12/11/25.
//

import Foundation

public enum iWrestleError {
    case noData
    case noUserEvents
    case locationError
    /// The fetch itself failed, usually no network. Kept apart from
    /// `noData` so a dropped connection doesn't read as an empty calendar.
    case loadFailed

    var title: String {
        switch self {
        case .noData:
            return "No events found."
        case .noUserEvents:
            return "No events yet."
        case .locationError:
            return "Where do you wrestle?"
        case .loadFailed:
            return "Can't load events."
        }
    }

    var description: String {
        switch self {
        case .noData:
            return "We'll let you know when new events are posted near you."
        case .noUserEvents:
            return "Add an event to get started."
        case .locationError:
            return "Pick your state to see tournaments, camps, and clinics."
        case .loadFailed:
            return "Check your connection and try again."
        }
    }

    var image: String {
        switch self {
        case .noData:
            return "icloud.slash"
        case .noUserEvents:
            return "magnifyingglass.circle"
        case .locationError:
            return "mappin.slash"
        case .loadFailed:
            return "wifi.slash"
        }
    }
}
