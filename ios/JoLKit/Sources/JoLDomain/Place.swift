import Foundation

public enum WeatherType: String, CaseIterable, Codable, Sendable {
    case indoor, outdoor, mixed
}

public enum BudgetSegment: String, CaseIterable, Codable, Sendable, Identifiable {
    case economy, mid, premium
    public var id: String { rawValue }
}

public enum PlaceCategory: String, CaseIterable, Codable, Sendable {
    case attraction, museum, theatre, park, nature, viewpoint
    case skiResort = "ski_resort"
    case cableCar = "cable_car"
    case activity, monument, religious, market, mall, restaurant, cafe, bar, other

    /// SF Symbol for list rows and the card header.
    public var symbol: String {
        switch self {
        case .attraction: "star"
        case .museum: "building.columns"
        case .theatre: "theatermasks"
        case .park: "tree"
        case .nature: "mountain.2"
        case .viewpoint: "binoculars"
        case .skiResort: "figure.skiing.downhill"
        case .cableCar: "cablecar"
        case .activity: "figure.skating"
        case .monument: "building.2"
        case .religious: "moon.stars"
        case .market: "basket"
        case .mall: "bag"
        case .restaurant: "fork.knife"
        case .cafe: "cup.and.saucer"
        case .bar: "wineglass"
        case .other: "mappin"
        }
    }

    public var isFood: Bool { [.restaurant, .cafe, .bar].contains(self) }
}

public struct Coordinate: Codable, Sendable, Hashable {
    public let latitude: Double
    public let longitude: Double
    public init(latitude: Double, longitude: Double) {
        self.latitude = latitude
        self.longitude = longitude
    }
}

/// A pin on the map / a row in a list.
public struct PlaceSummary: Identifiable, Codable, Sendable, Hashable {
    public let id: Int
    public let slug: String
    public let name: String
    public let category: PlaceCategory
    public let weatherType: WeatherType
    public let segment: BudgetSegment?
    public let coordinate: Coordinate
    public let avgCheckKZT: Int?
    public let entryPriceKZT: Int?
    /// nil = opening hours unknown.
    public let isOpenNow: Bool?
    public let isDayTrip: Bool
    public let rating: Double?
    public let photoURL: URL?
    public let distanceMeters: Double?

    public init(id: Int, slug: String, name: String, category: PlaceCategory, weatherType: WeatherType,
                segment: BudgetSegment?, coordinate: Coordinate, avgCheckKZT: Int?, entryPriceKZT: Int?,
                isOpenNow: Bool?, isDayTrip: Bool, rating: Double?, photoURL: URL?,
                distanceMeters: Double?) {
        self.id = id
        self.slug = slug
        self.name = name
        self.category = category
        self.weatherType = weatherType
        self.segment = segment
        self.coordinate = coordinate
        self.avgCheckKZT = avgCheckKZT
        self.entryPriceKZT = entryPriceKZT
        self.isOpenNow = isOpenNow
        self.isDayTrip = isDayTrip
        self.rating = rating
        self.photoURL = photoURL
        self.distanceMeters = distanceMeters
    }
}

public struct HoursInterval: Codable, Sendable, Hashable {
    public let opens: String
    public let closes: String
    public init(opens: String, closes: String) {
        self.opens = opens
        self.closes = closes
    }
}

public struct DayHours: Codable, Sendable, Hashable, Identifiable {
    /// 1 = Monday … 7 = Sunday.
    public let weekday: Int
    public let intervals: [HoursInterval]
    public var id: Int { weekday }
    public var isClosed: Bool { intervals.isEmpty }
    public init(weekday: Int, intervals: [HoursInterval]) {
        self.weekday = weekday
        self.intervals = intervals
    }
}

public struct Dish: Identifiable, Codable, Sendable, Hashable {
    public let id: Int
    public let slug: String
    public let name: String
    public let description: String?
    public let photoURL: URL?
    public init(id: Int, slug: String, name: String, description: String?, photoURL: URL?) {
        self.id = id
        self.slug = slug
        self.name = name
        self.description = description
        self.photoURL = photoURL
    }
}

/// Place card (SSOT §10). Crowd, best time and points arrive in phases 4, 5, 7.
public struct PlaceDetail: Identifiable, Codable, Sendable, Hashable {
    public let summary: PlaceSummary
    public let description: String?
    public let tags: [String]
    public let openingHours: String?
    public let weeklyHours: [DayHours]
    public let openStatusUntil: Date?
    public let visitDurationMinutes: Int?
    public let altitudeMeters: Int?
    public let remoteness: Double?
    public let photoURLs: [URL]
    public let dishes: [Dish]
    public let address: String?
    public let website: URL?
    public let phone: String?

    public var id: Int { summary.id }

    public init(summary: PlaceSummary, description: String?, tags: [String], openingHours: String?,
                weeklyHours: [DayHours], openStatusUntil: Date?, visitDurationMinutes: Int?,
                altitudeMeters: Int?, remoteness: Double?, photoURLs: [URL], dishes: [Dish],
                address: String?, website: URL?, phone: String?) {
        self.summary = summary
        self.description = description
        self.tags = tags
        self.openingHours = openingHours
        self.weeklyHours = weeklyHours
        self.openStatusUntil = openStatusUntil
        self.visitDurationMinutes = visitDurationMinutes
        self.altitudeMeters = altitudeMeters
        self.remoteness = remoteness
        self.photoURLs = photoURLs
        self.dishes = dishes
        self.address = address
        self.website = website
        self.phone = phone
    }
}

/// Explore screen filters (SSOT §10): indoor/outdoor, segment, open now.
public struct PlaceFilter: Equatable, Sendable {
    public var weatherType: WeatherType?
    public var segment: BudgetSegment?
    public var openNow: Bool
    public var query: String

    public init(weatherType: WeatherType? = nil, segment: BudgetSegment? = nil, openNow: Bool = false,
                query: String = "") {
        self.weatherType = weatherType
        self.segment = segment
        self.openNow = openNow
        self.query = query
    }

    public var isEmpty: Bool { weatherType == nil && segment == nil && !openNow && query.isEmpty }

    /// Local filtering, used when the list comes from the offline cache.
    public func matches(_ place: PlaceSummary) -> Bool {
        if let weatherType {
            // "Indoor" keeps mixed places too: they work in bad weather (SSOT §5 table).
            let ok = place.weatherType == weatherType || place.weatherType == .mixed
            if !ok { return false }
        }
        if let segment, place.segment != segment { return false }
        if openNow, place.isOpenNow != true { return false }
        let q = query.trimmingCharacters(in: .whitespaces)
        if !q.isEmpty, !place.name.localizedCaseInsensitiveContains(q) { return false }
        return true
    }
}

public struct OfflineRegion: Codable, Sendable, Hashable, Identifiable {
    public let id: String
    public let southWest: Coordinate
    public let northEast: Coordinate
    public let minZoom: Double
    public let maxZoom: Double
    public init(id: String, southWest: Coordinate, northEast: Coordinate, minZoom: Double, maxZoom: Double) {
        self.id = id
        self.southWest = southWest
        self.northEast = northEast
        self.minZoom = minZoom
        self.maxZoom = maxZoom
    }
}

public struct AppConfig: Codable, Sendable, Hashable {
    public let styleURL: URL
    public let center: Coordinate
    public let zoom: Double
    public let offlineRegions: [OfflineRegion]
    /// KZT per one unit of the currency.
    public let kztPerUnit: [Currency: Double]

    public init(styleURL: URL, center: Coordinate, zoom: Double, offlineRegions: [OfflineRegion],
                kztPerUnit: [Currency: Double]) {
        self.styleURL = styleURL
        self.center = center
        self.zoom = zoom
        self.offlineRegions = offlineRegions
        self.kztPerUnit = kztPerUnit
    }

    public func styleURL(for language: AppLanguage) -> URL {
        var components = URLComponents(url: styleURL, resolvingAgainstBaseURL: false)
        components?.queryItems = [URLQueryItem(name: "lang", value: language.rawValue)]
        return components?.url ?? styleURL
    }
}
