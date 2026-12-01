//
//  Event.swift
//  iWrestle
//
//  Created by Brock Zacherl on 11/26/25.
//

import Foundation
import CloudKit


struct Event: Identifiable, Hashable {
    let record: CKRecord
    let userID: CKRecord.Reference
    var eventType: String // Tournament,Camp,Clinic
    var name: String
    var date: Date
    var location: CLLocation
    var address: String
    var ageGroups: [String]
    /// Nil when the record came from a list query, which leaves both assets
    /// out so rows can show before any file downloads; `LogoManager` loads
    /// it afterwards.
    var logo: URL?
    /// Nil when the record came from a list query, which leaves the flyer
    /// out; `CloudKitManager.fetchFlyer(for:)` loads it on demand.
    var flyer: URL?
    var registration: String?
    /// The listing's page on the site the pipeline read it from. Events
    /// people create in the app have none.
    var eventPage: String? = nil

    var eventContactFirstName: String
    var eventContactLastName: String
    var eventContactEmail: String
    var eventContactPhone: String
    
    var id: CKRecord.ID {record.recordID}
}

extension Event {
    static let recordType = "Event"          // CloudKit Record Type
    enum Field {
        static let userID = "userID"
        static let type = "eventType"
        static let name = "name"             // String
        static let date = "date"             // Date
        static let photo = "photo"           // Asset
        static let location = "location"
        static let address = "address"
        static let ageGroups = "ageGroups"
        static let logo = "logo"
        static let flyer = "flyer"
        static let eventContactFirstName = "eventContactFirstName"
        static let eventContactLastName = "eventContactLastName"
        static let eventContactEmail = "eventContactEmail"
        static let eventContactPhone = "eventContactPhone"
        static let registration = "registration"
        static let eventPage = "eventPage"   // written by the pipeline only

        /// What list and map queries fetch: every field `init?(safeRecord:)`
        /// needs, and neither asset. CloudKit downloads an asset's file
        /// before it hands the record over, so asking for the logo here
        /// holds every row back until every logo is on disk. A key missing
        /// here makes every event fail to decode and every list come back
        /// empty, so EventDecodingTests pins it.
        static let listKeys: [CKRecord.FieldKey] = [
            userID, type, name, date, location, address, ageGroups,
            registration, eventPage, eventContactFirstName, eventContactLastName,
            eventContactEmail, eventContactPhone,
        ]
    }
}


extension Event {
    init (record: CKRecord) {
        self.record = record
        self.userID = record[Event.Field.userID] as! CKRecord.Reference
        self.eventType = record[Event.Field.type] as! String
        self.registration = record[Event.Field.registration] as? String
        self.eventPage = record[Event.Field.eventPage] as? String
        self.name = record[Event.Field.name] as! String
        self.date = record[Event.Field.date] as! Date
        self.location = record[Event.Field.location] as! CLLocation
        self.address = record[Event.Field.address] as! String
        self.ageGroups = record[Event.Field.ageGroups] as! [String]
        self.logo = (record[Event.Field.logo] as? CKAsset)?.fileURL
        self.flyer = (record[Event.Field.flyer] as? CKAsset)?.fileURL

        self.eventContactFirstName = record[Event.Field.eventContactFirstName] as! String
        self.eventContactLastName = record[Event.Field.eventContactLastName] as! String
        self.eventContactEmail = record[Event.Field.eventContactEmail] as! String
        self.eventContactPhone = record[Event.Field.eventContactPhone] as? String ?? ""
    }

    init?(safeRecord record: CKRecord) {
        guard let userID = record[Event.Field.userID] as? CKRecord.Reference,
              let eventType = record[Event.Field.type] as? String,
              let name = record[Event.Field.name] as? String,
              let date = record[Event.Field.date] as? Date,
              let location = record[Event.Field.location] as? CLLocation,
              let address = record[Event.Field.address] as? String,
              let ageGroups = record[Event.Field.ageGroups] as? [String],
              let contactFirstName = record[Event.Field.eventContactFirstName] as? String,
              let contactLastName = record[Event.Field.eventContactLastName] as? String,
              let contactEmail = record[Event.Field.eventContactEmail] as? String
        else { return nil }

        self.record = record
        self.userID = userID
        self.eventType = eventType
        self.registration = record[Event.Field.registration] as? String
        self.eventPage = record[Event.Field.eventPage] as? String
        self.name = name
        self.date = date
        self.location = location
        self.address = address
        self.ageGroups = ageGroups
        self.logo = (record[Event.Field.logo] as? CKAsset)?.fileURL
        self.flyer = (record[Event.Field.flyer] as? CKAsset)?.fileURL
        self.eventContactFirstName = contactFirstName
        self.eventContactLastName = contactLastName
        self.eventContactEmail = contactEmail
        // Phone is optional; the detail screen hides an empty row.
        self.eventContactPhone = record[Event.Field.eventContactPhone] as? String ?? ""
    }
}

extension Event {
    /// Where the detail screen's main button goes.
    enum PrimaryLink: Equatable {
        case register(URL)
        case eventPage(URL)
    }

    /// The registration link, else the source's event page, else nothing.
    var primaryLink: PrimaryLink? {
        if let url = Self.webURL(registration) { return .register(url) }
        if let url = Self.webURL(eventPage) { return .eventPage(url) }
        return nil
    }

    private static func webURL(_ string: String?) -> URL? {
        guard let url = string.flatMap(URL.web),
              let scheme = url.scheme?.lowercased(), ["http", "https"].contains(scheme),
              url.user == nil, url.host()?.contains(".") == true  // "TBD", "coach@club.com"
        else { return nil }
        return url
    }
}
