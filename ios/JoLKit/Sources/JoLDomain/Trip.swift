import Foundation

// Trip domain (phase 2): what the tourist answers in onboarding (`TripDraft`) and what the server
// plans (`Trip`). Enums cross the wire by raw value, so unknown values degrade to a default.

public enum TripPace: String, CaseIterable, Codable, Sendable, Identifiable {
    case calm, active
    public var id: String { rawValue }
}

public enum TripTransport: String, CaseIterable, Codable, Sendable, Identifiable {
    case walkTransit = "walk_transit"
    case taxi
    case ownCar = "own_car"
    public var id: String { rawValue }
}

public enum TripStyle: String, CaseIterable, Codable, Sendable, Identifiable {
    case nature, city, food, history, nightlife, quiet
    public var id: String { rawValue }
}

public enum LodgingMode: String, CaseIterable, Codable, Sendable, Identifiable {
    case booked, suggest, ignore
    public var id: String { rawValue }
}

public enum BudgetScope: String, CaseIterable, Codable, Sendable, Identifiable {
    case trip, day
    public var id: String { rawValue }
}

public enum TravelMode: String, Codable, Sendable {
    case walk, transit, taxi, car, transfer
}

public enum TripItemKind: String, Codable, Sendable {
    case sight, meal
}

public enum TripItemStatus: String, Codable, Sendable {
    case planned, visited, skipped
}

public enum WishKind: String, Codable, Sendable {
    case place, dish
}

public enum WishStatus: String, Codable, Sendable {
    case planned, unplaced
}

// MARK: - Onboarding answers

public struct StayDraft: Sendable, Equatable, Identifiable {
    public let id: UUID
    public var address: String
    public var pricePerNight: Int?

    public init(id: UUID = UUID(), address: String = "", pricePerNight: Int? = nil) {
        self.id = id
        self.address = address
        self.pricePerNight = pricePerNight
    }
}

/// Answers to the six onboarding questions (SSOT §3). Steps 1–2 are required; skipping the rest
/// (or `topRoute`) gives the "Top Almaty" route.
public struct TripDraft: Sendable, Equatable {
    public static let maxDays = 30

    public var days = 3
    /// nil = "I don't know the dates".
    public var startDate: Date?
    public var currency: Currency
    public var budgetAmount: Int?
    public var budgetScope: BudgetScope = .trip
    public var includesLodging = true
    /// Chosen instead of an amount.
    public var segment: BudgetSegment?
    public var lodgingMode: LodgingMode = .ignore
    public var stays: [StayDraft] = []
    public var placeIDs: [Int] = []
    public var dishIDs: [Int] = []
    public var styles: Set<TripStyle> = []
    public var pace: TripPace = .calm
    public var transport: TripTransport = .walkTransit
    public var topRoute = false

    public init(currency: Currency = .USD) {
        self.currency = currency
    }

    /// Step 2 is answered with an amount or a segment.
    public var hasBudget: Bool { (budgetAmount ?? 0) > 0 || segment != nil }

    public func isStepAnswered(_ step: Int) -> Bool {
        switch step {
        case 0: days >= 1 && days <= Self.maxDays
        case 1: hasBudget
        default: true
        }
    }

    public static let isoDay: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()
}

// MARK: - Planned trip

public struct TripLeg: Codable, Sendable, Hashable {
    public let mode: TravelMode
    public let minutes: Int
    public let distanceMeters: Int
    public let costKZT: Int

    public init(mode: TravelMode, minutes: Int, distanceMeters: Int, costKZT: Int) {
        self.mode = mode
        self.minutes = minutes
        self.distanceMeters = distanceMeters
        self.costKZT = costKZT
    }
}

public struct TripAlternative: Codable, Sendable, Hashable, Identifiable {
    public var id: Int { placeID }
    public let placeID: Int
    public let name: String
    public let segment: BudgetSegment
    public let costKZT: Int

    public init(placeID: Int, name: String, segment: BudgetSegment, costKZT: Int) {
        self.placeID = placeID
        self.name = name
        self.segment = segment
        self.costKZT = costKZT
    }
}

public struct TripItem: Codable, Sendable, Hashable, Identifiable {
    public let id: Int
    public let position: Int
    public let kind: TripItemKind
    public let place: PlaceSummary
    /// Minutes from midnight.
    public let startMinute: Int
    public let durationMinutes: Int
    public let isMandatory: Bool
    public let costKZT: Int
    public var status: TripItemStatus
    /// "Why this place today" (server template, in the trip language).
    public let reason: String
    public var legToNext: TripLeg?
    public let alternatives: [TripAlternative]

    public init(id: Int, position: Int, kind: TripItemKind, place: PlaceSummary, startMinute: Int,
                durationMinutes: Int, isMandatory: Bool, costKZT: Int, status: TripItemStatus,
                reason: String, legToNext: TripLeg?, alternatives: [TripAlternative]) {
        self.id = id
        self.position = position
        self.kind = kind
        self.place = place
        self.startMinute = startMinute
        self.durationMinutes = durationMinutes
        self.isMandatory = isMandatory
        self.costKZT = costKZT
        self.status = status
        self.reason = reason
        self.legToNext = legToNext
        self.alternatives = alternatives
    }

    public var endMinute: Int { startMinute + durationMinutes }
}

public struct TripWeather: Codable, Sendable, Hashable {
    /// "forecast" or "climate" (seasonal norm when the date is beyond the forecast).
    public let source: String
    public let condition: String
    public let tempMin: Double?
    public let tempMax: Double?

    public init(source: String, condition: String, tempMin: Double?, tempMax: Double?) {
        self.source = source
        self.condition = condition
        self.tempMin = tempMin
        self.tempMax = tempMax
    }

    public var isForecast: Bool { source == "forecast" }
}

public struct TripDay: Codable, Sendable, Hashable, Identifiable {
    public let id: Int
    /// 0-based.
    public let index: Int
    /// yyyy-MM-dd, nil when dates are unknown.
    public let date: String?
    public let themeLabel: String
    public let isExcursion: Bool
    public let overnight: Bool
    public let weather: TripWeather
    public let spendKZT: Int
    public let lodgingKZT: Int
    public let totalKZT: Int
    public var items: [TripItem]
    /// Bumped by the server on every plan-changing edit; edits name the version they were made on.
    public let version: Int
    /// The tourist's own choice of transport for the whole day (nil = as planned).
    public let dayMode: TravelMode?

    public init(id: Int, index: Int, date: String?, themeLabel: String, isExcursion: Bool, overnight: Bool,
                weather: TripWeather, spendKZT: Int, lodgingKZT: Int, totalKZT: Int, items: [TripItem],
                version: Int = 1, dayMode: TravelMode? = nil) {
        self.id = id
        self.index = index
        self.date = date
        self.themeLabel = themeLabel
        self.isExcursion = isExcursion
        self.overnight = overnight
        self.weather = weather
        self.spendKZT = spendKZT
        self.lodgingKZT = lodgingKZT
        self.totalKZT = totalKZT
        self.items = items
        self.version = version
        self.dayMode = dayMode
    }

    public var sights: [TripItem] { items.filter { $0.kind == .sight } }

    public var parsedDate: Date? { date.flatMap { TripDraft.isoDay.date(from: $0) } }
}

/// A place or dish the tourist asked for; `unplaced` ones go to the "didn't fit" list.
public struct TripWish: Codable, Sendable, Hashable, Identifiable {
    public let id: Int
    public let kind: WishKind
    public let title: String
    public let status: WishStatus
    public let reasonText: String?

    public init(id: Int, kind: WishKind, title: String, status: WishStatus, reasonText: String?) {
        self.id = id
        self.kind = kind
        self.title = title
        self.status = status
        self.reasonText = reasonText
    }
}

public struct TripBudget: Codable, Sendable, Hashable {
    public let segment: BudgetSegment
    public let currency: Currency
    public let budgetTotalKZT: Int?
    public let dailyBudgetKZT: Int?
    public let plannedSpendKZT: Int
    public let plannedLodgingKZT: Int
    public let plannedTotalKZT: Int
    public let overBudgetPercent: Int?

    public init(segment: BudgetSegment, currency: Currency, budgetTotalKZT: Int?, dailyBudgetKZT: Int?,
                plannedSpendKZT: Int, plannedLodgingKZT: Int, plannedTotalKZT: Int, overBudgetPercent: Int?) {
        self.segment = segment
        self.currency = currency
        self.budgetTotalKZT = budgetTotalKZT
        self.dailyBudgetKZT = dailyBudgetKZT
        self.plannedSpendKZT = plannedSpendKZT
        self.plannedLodgingKZT = plannedLodgingKZT
        self.plannedTotalKZT = plannedTotalKZT
        self.overBudgetPercent = overBudgetPercent
    }
}

public struct TripWarning: Codable, Sendable, Hashable, Identifiable {
    public var id: String { "\(code)#\(day.map(String.init) ?? "-")" }
    public let code: String
    public let message: String
    public let day: Int?

    public init(code: String, message: String, day: Int?) {
        self.code = code
        self.message = message
        self.day = day
    }
}

public struct Trip: Codable, Sendable, Hashable, Identifiable {
    public let id: String
    public let createdAt: Date
    /// False until the trip belongs to an account.
    public var saved: Bool
    /// Only in the generate response of an anonymous trip.
    public let claimToken: String?
    public let startDate: String?
    public let daysCount: Int
    public let isTopRoute: Bool
    public var days: [TripDay]
    public let wishes: [TripWish]
    public let budget: TripBudget
    public let warnings: [TripWarning]

    public init(id: String, createdAt: Date, saved: Bool, claimToken: String?, startDate: String?,
                daysCount: Int, isTopRoute: Bool, days: [TripDay], wishes: [TripWish],
                budget: TripBudget, warnings: [TripWarning]) {
        self.id = id
        self.createdAt = createdAt
        self.saved = saved
        self.claimToken = claimToken
        self.startDate = startDate
        self.daysCount = daysCount
        self.isTopRoute = isTopRoute
        self.days = days
        self.wishes = wishes
        self.budget = budget
        self.warnings = warnings
    }

    /// Wishes that did not make it into the plan.
    public var unplaced: [TripWish] { wishes.filter { $0.status == .unplaced } }
    public var itemsCount: Int { days.reduce(0) { $0 + $1.items.count } }
}

// MARK: - Account

public struct UserAccount: Codable, Sendable, Hashable {
    public let id: String
    public let email: String?
    public let language: AppLanguage
    public let currency: Currency

    public init(id: String, email: String?, language: AppLanguage, currency: Currency) {
        self.id = id
        self.email = email
        self.language = language
        self.currency = currency
    }
}

public struct AuthSession: Sendable, Equatable {
    public let accessToken: String
    public let refreshToken: String
    public let expiresAt: Date
    public let user: UserAccount

    public init(accessToken: String, refreshToken: String, expiresAt: Date, user: UserAccount) {
        self.accessToken = accessToken
        self.refreshToken = refreshToken
        self.expiresAt = expiresAt
        self.user = user
    }
}

public enum TimeFormat {
    /// 570 → "09:30".
    public static func clock(_ minuteOfDay: Int) -> String {
        let m = ((minuteOfDay % 1440) + 1440) % 1440
        return String(format: "%02d:%02d", m / 60, m % 60)
    }
}

/// A row in "my trips".
public struct TripSummary: Sendable, Hashable, Identifiable {
    public let id: String
    public let createdAt: Date
    public let daysCount: Int
    public let startDate: String?
    public let segment: BudgetSegment
    public let itemsCount: Int

    public init(id: String, createdAt: Date, daysCount: Int, startDate: String?, segment: BudgetSegment,
                itemsCount: Int) {
        self.id = id
        self.createdAt = createdAt
        self.daysCount = daysCount
        self.startDate = startDate
        self.segment = segment
        self.itemsCount = itemsCount
    }
}
