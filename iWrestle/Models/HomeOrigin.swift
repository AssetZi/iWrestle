//
//  HomeOrigin.swift
//  iWrestle
//
//  Where the home feed searches from, and where the weekly digest counts
//  from: one order for both.
//

import CoreLocation

/// Where the home feed searches from.
nonisolated enum HomeOrigin: Equatable {
    /// The live fix, or the last session's until it arrives.
    case location(CLLocation)
    /// Location is off and the family picked a state.
    case state(USState)
    /// Location is off and no state is picked: ask for one.
    case needsState
    /// No fix yet and permission not denied: leave the screen as is.
    case waiting

    /// A live fix always wins. The last session's location is used only
    /// while permission isn't denied, so a search from it doesn't show
    /// after location was turned off.
    static func resolve(fix: CLLocation?, lastKnown: CLLocation?,
                        denied: Bool, chosenState: USState?) -> HomeOrigin {
        if let fix { return .location(fix) }
        if !denied, let lastKnown { return .location(lastKnown) }
        if let chosenState { return .state(chosenState) }
        return denied ? .needsState : .waiting
    }

    /// Where distances are measured from; nil unless searching from a
    /// location.
    var userLocation: CLLocation? {
        if case .location(let location) = self { return location }
        return nil
    }

    /// The picked state, when the search goes out from one.
    var searchState: USState? {
        if case .state(let state) = self { return state }
        return nil
    }

    /// Where the search goes out from; nil when there is nothing to search
    /// from.
    var searchCentre: CLLocation? {
        userLocation ?? searchState?.center
    }
}
