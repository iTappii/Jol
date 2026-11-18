import Foundation
import JoLDomain

// Phase 1: config, places, dishes. Enums cross the boundary by raw value, so the mapping does
// not depend on how the generator names Swift enum cases.

extension JoLAPIClient {
    public func appConfig() async throws -> AppConfig {
        switch try await client.getAppConfig() {
        case .ok(let ok):
            return try Self.mapConfig(ok.body.json)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    public func places(filter: PlaceFilter, language: AppLanguage, limit: Int = 500) async throws -> [PlaceSummary] {
        let query = Operations.listPlaces.Input.Query(
            lang: Components.Schemas.Language(rawValue: language.rawValue),
            q: filter.query.isEmpty ? nil : filter.query,
            weather_type: filter.weatherType.flatMap { Components.Schemas.WeatherType(rawValue: $0.rawValue) },
            segment: filter.segment.flatMap { Components.Schemas.BudgetSegment(rawValue: $0.rawValue) },
            open_now: filter.openNow ? true : nil,
            limit: limit
        )
        switch try await client.listPlaces(query: query) {
        case .ok(let ok):
            return try ok.body.json.items.compactMap(Self.mapSummary)
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    public func nearbyPlaces(around point: Coordinate, radiusMeters: Int = 3000,
                             language: AppLanguage) async throws -> [PlaceSummary] {
        let query = Operations.listNearbyPlaces.Input.Query(
            lat: point.latitude,
            lon: point.longitude,
            radius_m: radiusMeters,
            lang: Components.Schemas.Language(rawValue: language.rawValue)
        )
        switch try await client.listNearbyPlaces(query: query) {
        case .ok(let ok):
            return try ok.body.json.items.compactMap(Self.mapSummary)
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    public func place(id: Int, language: AppLanguage) async throws -> PlaceDetail {
        let output = try await client.getPlace(
            path: .init(place_id: id),
            query: .init(lang: Components.Schemas.Language(rawValue: language.rawValue))
        )
        switch output {
        case .ok(let ok):
            let body = try ok.body.json
            guard let detail = Self.mapDetail(body) else { throw APIError.unexpectedStatus(200) }
            return detail
        case .notFound:
            throw APIError.notFound
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    public func dishes(language: AppLanguage) async throws -> [Dish] {
        let output = try await client.listDishes(
            query: .init(lang: Components.Schemas.Language(rawValue: language.rawValue))
        )
        switch output {
        case .ok(let ok):
            return try ok.body.json.items.map(Self.mapDish)
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }
}

// MARK: - Mapping (generated -> domain)

extension JoLAPIClient {
    static func mapConfig(_ c: Components.Schemas.AppConfig) throws -> AppConfig {
        guard let style = URL(string: c.style_url) else { throw APIError.unexpectedStatus(200) }
        var rates: [Currency: Double] = [:]
        for rate in c.currency_rates {
            if let currency = Currency(rawValue: rate.currency.rawValue) {
                rates[currency] = rate.kzt_per_unit
            }
        }
        return AppConfig(
            styleURL: style,
            center: Coordinate(latitude: c.map_center_lat, longitude: c.map_center_lon),
            zoom: c.map_zoom,
            offlineRegions: c.offline_regions.map {
                OfflineRegion(
                    id: $0.id,
                    southWest: Coordinate(latitude: $0.min_lat, longitude: $0.min_lon),
                    northEast: Coordinate(latitude: $0.max_lat, longitude: $0.max_lon),
                    minZoom: Double($0.min_zoom),
                    maxZoom: Double($0.max_zoom)
                )
            },
            kztPerUnit: rates
        )
    }

    /// Unknown enum values (a newer server) drop the place instead of failing the whole list.
    static func mapSummary(_ p: Components.Schemas.PlaceSummary) -> PlaceSummary? {
        guard
            let category = PlaceCategory(rawValue: p.category.rawValue),
            let weather = WeatherType(rawValue: p.weather_type.rawValue)
        else { return nil }
        return PlaceSummary(
            id: p.id,
            slug: p.slug,
            name: p.name,
            category: category,
            weatherType: weather,
            segment: p.segment.flatMap { BudgetSegment(rawValue: $0.rawValue) },
            coordinate: Coordinate(latitude: p.lat, longitude: p.lon),
            avgCheckKZT: p.avg_check_kzt,
            entryPriceKZT: p.entry_price_kzt,
            isOpenNow: p.is_open_now,
            isDayTrip: p.is_day_trip,
            rating: p.rating,
            photoURL: p.photo_url.flatMap(URL.init(string:)),
            distanceMeters: p.distance_m
        )
    }

    static func mapDetail(_ d: Components.Schemas.PlaceDetail) -> PlaceDetail? {
        guard
            let category = PlaceCategory(rawValue: d.category.rawValue),
            let weather = WeatherType(rawValue: d.weather_type.rawValue)
        else { return nil }
        let summary = PlaceSummary(
            id: d.id,
            slug: d.slug,
            name: d.name,
            category: category,
            weatherType: weather,
            segment: d.segment.flatMap { BudgetSegment(rawValue: $0.rawValue) },
            coordinate: Coordinate(latitude: d.lat, longitude: d.lon),
            avgCheckKZT: d.avg_check_kzt,
            entryPriceKZT: d.entry_price_kzt,
            isOpenNow: d.is_open_now,
            isDayTrip: d.is_day_trip,
            rating: d.rating,
            photoURL: d.photo_url.flatMap(URL.init(string:)),
            distanceMeters: d.distance_m
        )
        return PlaceDetail(
            summary: summary,
            description: d.description,
            tags: d.tags,
            openingHours: d.opening_hours,
            weeklyHours: d.weekly_hours.map { day in
                DayHours(
                    weekday: day.weekday,
                    intervals: day.intervals.map { HoursInterval(opens: $0.opens, closes: $0.closes) }
                )
            },
            openStatusUntil: d.open_status_until,
            visitDurationMinutes: d.visit_duration_min,
            altitudeMeters: d.altitude_m,
            remoteness: d.remoteness,
            photoURLs: d.photo_urls.compactMap(URL.init(string:)),
            dishes: d.dishes.map(Self.mapDish),
            address: d.address,
            website: d.website.flatMap(URL.init(string:)),
            phone: d.phone
        )
    }

    static func mapDish(_ d: Components.Schemas.DishSummary) -> Dish {
        Dish(
            id: d.id,
            slug: d.slug,
            name: d.name,
            description: d.description,
            photoURL: d.photo_url.flatMap(URL.init(string:))
        )
    }
}
