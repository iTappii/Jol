import Foundation
import JoLDomain

/// The generated client owns the transport; trip payloads are large, so they cross into the domain
/// through the (identical) JSON representation instead of a field-by-field copy. Requests are built
/// as dictionaries and decoded into the generated types, responses are re-encoded and decoded into
/// private wire structs. Both stay in lock-step with `openapi.json` because the generated types do
/// the real (de)serialisation.
enum WireBridge {
    static func request<T: Decodable>(_ type: T.Type, _ dict: [String: Any]) throws -> T {
        let data = try JSONSerialization.data(withJSONObject: dict)
        return try JSONDecoder().decode(T.self, from: data)
    }

    static func decode<W: Decodable>(_ type: W.Type, from generated: some Encodable) throws -> W {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        let data = try encoder.encode(generated)
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        decoder.dateDecodingStrategy = .iso8601
        return try decoder.decode(W.self, from: data)
    }
}

struct WirePlace: Decodable {
    let id: Int
    let slug: String
    let name: String
    let category: String
    let weatherType: String
    let segment: String?
    let lat: Double
    let lon: Double
    let avgCheckKzt: Int?
    let entryPriceKzt: Int?
    let isOpenNow: Bool?
    let isDayTrip: Bool
    let rating: Double?
    let photoUrl: String?
    let distanceM: Double?

    var domain: PlaceSummary {
        PlaceSummary(
            id: id, slug: slug, name: name,
            category: PlaceCategory(rawValue: category) ?? .other,
            weatherType: WeatherType(rawValue: weatherType) ?? .mixed,
            segment: segment.flatMap(BudgetSegment.init(rawValue:)),
            coordinate: Coordinate(latitude: lat, longitude: lon),
            avgCheckKZT: avgCheckKzt, entryPriceKZT: entryPriceKzt,
            isOpenNow: isOpenNow, isDayTrip: isDayTrip, rating: rating,
            photoURL: photoUrl.flatMap(URL.init(string:)), distanceMeters: distanceM
        )
    }
}

struct WireDish: Decodable {
    let id: Int
    let name: String
}

struct WireLeg: Decodable {
    let mode: String
    let minutes: Int
    let distanceM: Int
    let costKzt: Int

    var domain: TripLeg {
        TripLeg(mode: TravelMode(rawValue: mode) ?? .walk, minutes: minutes,
                distanceMeters: distanceM, costKZT: costKzt)
    }
}

struct WireAlternative: Decodable {
    let placeId: Int
    let name: String
    let segment: String
    let costKzt: Int
}

struct WireItem: Decodable {
    let id: Int
    let position: Int
    let kind: String
    let startMinute: Int
    let durationMin: Int
    let isMandatory: Bool
    let costKzt: Int
    let status: String
    let reason: String
    let place: WirePlace
    let legToNext: WireLeg?
    let alternatives: [WireAlternative]
}

struct WireWeather: Decodable {
    let source: String
    let condition: String
    let tMin: Double?
    let tMax: Double?
}

struct WireDay: Decodable {
    let id: Int
    let version: Int
    let dayMode: String?
    let index: Int
    let date: String?
    let themeLabel: String
    let isExcursion: Bool
    let overnight: Bool
    let weather: WireWeather
    let spendKzt: Int
    let lodgingKzt: Int
    let totalKzt: Int
    let items: [WireItem]
}

struct WireWish: Decodable {
    let id: Int
    let kind: String
    let status: String
    let place: WirePlace?
    let dish: WireDish?
    let reasonText: String?
}

struct WireBudget: Decodable {
    let segment: String
    let currency: String
    let budgetTotalKzt: Int?
    let dailyBudgetKzt: Int?
    let plannedSpendKzt: Int
    let plannedLodgingKzt: Int
    let plannedTotalKzt: Int
    let overBudgetPct: Int?
}

struct WireWarning: Decodable {
    let code: String
    let message: String
    let day: Int?
}

struct WireTrip: Decodable {
    let id: String
    let createdAt: Date
    let saved: Bool
    let claimToken: String?
    let startDate: String?
    let daysCount: Int
    let isTopRoute: Bool
    let days: [WireDay]
    let wishes: [WireWish]
    let budget: WireBudget
    let warnings: [WireWarning]

    var domain: Trip {
        Trip(
            id: id, createdAt: createdAt, saved: saved, claimToken: claimToken, startDate: startDate,
            daysCount: daysCount, isTopRoute: isTopRoute,
            days: days.map(\.domain),
            wishes: wishes.map(\.domain),
            budget: TripBudget(
                segment: BudgetSegment(rawValue: budget.segment) ?? .mid,
                currency: Currency(rawValue: budget.currency) ?? .KZT,
                budgetTotalKZT: budget.budgetTotalKzt, dailyBudgetKZT: budget.dailyBudgetKzt,
                plannedSpendKZT: budget.plannedSpendKzt, plannedLodgingKZT: budget.plannedLodgingKzt,
                plannedTotalKZT: budget.plannedTotalKzt, overBudgetPercent: budget.overBudgetPct
            ),
            warnings: warnings.map { TripWarning(code: $0.code, message: $0.message, day: $0.day) }
        )
    }
}

extension WireDay {
    var domain: TripDay {
        TripDay(
            id: id, index: index, date: date, themeLabel: themeLabel, isExcursion: isExcursion,
            overnight: overnight,
            weather: TripWeather(source: weather.source, condition: weather.condition,
                                 tempMin: weather.tMin, tempMax: weather.tMax),
            spendKZT: spendKzt, lodgingKZT: lodgingKzt, totalKZT: totalKzt,
            items: items.map(\.domain), version: version,
            dayMode: dayMode.flatMap(TravelMode.init(rawValue:))
        )
    }
}

extension WireItem {
    var domain: TripItem {
        TripItem(
            id: id, position: position, kind: TripItemKind(rawValue: kind) ?? .sight, place: place.domain,
            startMinute: startMinute, durationMinutes: durationMin, isMandatory: isMandatory,
            costKZT: costKzt, status: TripItemStatus(rawValue: status) ?? .planned, reason: reason,
            legToNext: legToNext?.domain,
            alternatives: alternatives.map {
                TripAlternative(placeID: $0.placeId, name: $0.name,
                                segment: BudgetSegment(rawValue: $0.segment) ?? .mid, costKZT: $0.costKzt)
            }
        )
    }
}

extension WireWish {
    var domain: TripWish {
        TripWish(id: id, kind: WishKind(rawValue: kind) ?? .place,
                 title: place?.name ?? dish?.name ?? "",
                 status: WishStatus(rawValue: status) ?? .planned, reasonText: reasonText)
    }
}

struct WireTripListItem: Decodable {
    let id: String
    let createdAt: Date
    let daysCount: Int
    let segment: String
    let startDate: String?
    let itemsCount: Int
}

struct WireTripList: Decodable {
    let items: [WireTripListItem]
}

struct WireUser: Decodable {
    let id: String
    let email: String?
    let language: String
    let currency: String

    var domain: UserAccount {
        UserAccount(id: id, email: email, language: AppLanguage(rawValue: language) ?? .en,
                    currency: Currency(rawValue: currency) ?? .USD)
    }
}

struct WireSession: Decodable {
    let accessToken: String
    let refreshToken: String
    let expiresIn: Int
    let user: WireUser

    var domain: AuthSession {
        AuthSession(accessToken: accessToken, refreshToken: refreshToken,
                    expiresAt: Date().addingTimeInterval(TimeInterval(expiresIn)), user: user.domain)
    }
}

// MARK: - Phase 3

struct WireProblem: Decodable {
    let code: String?
    let detail: String?
}

struct WireReplacement: Decodable {
    let place: WirePlace
    let costKzt: Int
    let costDeltaKzt: Int
    let distanceM: Int
    let sameCategory: Bool
}

struct WireReplacementList: Decodable {
    let items: [WireReplacement]
}

struct WireStep: Decodable {
    let kind: String
    let minutes: Int
    let distanceM: Int
    let line: String?
    let fromStop: String?
    let toStop: String?
    let stops: Int?
    let headsign: String?
}

struct WireOption: Decodable {
    let mode: String
    let minutes: Int
    let costKzt: Int
}

struct WirePoint: Decodable {
    let lat: Double
    let lon: Double
}

struct WireDirections: Decodable {
    let mode: String
    let minutes: Int
    let distanceM: Int
    let costKzt: Int
    let estimated: Bool
    let steps: [WireStep]
    let path: [WirePoint]
    let options: [WireOption]
    let advice: String?

    var domain: Directions {
        Directions(
            mode: TravelMode(rawValue: mode) ?? .walk, minutes: minutes, distanceMeters: distanceM,
            costKZT: costKzt, estimated: estimated,
            steps: steps.enumerated().map { index, step in
                DirectionStep(id: index, kind: step.kind, minutes: step.minutes, distanceMeters: step.distanceM,
                              line: step.line, headsign: step.headsign, fromStop: step.fromStop,
                              toStop: step.toStop, stops: step.stops)
            },
            path: path.map { Coordinate(latitude: $0.lat, longitude: $0.lon) },
            options: options.map { DirectionOption(mode: $0.mode, minutes: $0.minutes, costKZT: $0.costKzt) },
            advice: advice
        )
    }
}
