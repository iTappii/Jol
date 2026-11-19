import Foundation

// Phase 4: the weather suggests changes to the plan (SSOT §5). The plan never changes by itself:
// the server makes a proposal, the tourist accepts it with one tap or declines it.

public enum ProposalKind: String, Codable, Sendable {
    /// "В воскресенье дождь — поменять дни".
    case swapDays = "swap_days"
    /// It rains now and the next point is outdoors: an indoor place close by.
    case indoorAlternative = "indoor_alternative"
    /// A storm over a mountain trip: take it out of the plan.
    case removeExcursion = "remove_excursion"
}

public enum ProposalStatus: String, Codable, Sendable {
    case proposed, accepted, declined, expired
}

/// A day a proposal is about; `index` is 0-based.
public struct ProposalDay: Codable, Sendable, Hashable {
    public let dayID: Int
    public let index: Int
    /// yyyy-MM-dd.
    public let date: String?
    /// clear | cloudy | rain | heat | frost | storm.
    public let condition: String

    public init(dayID: Int, index: Int, date: String?, condition: String) {
        self.dayID = dayID
        self.index = index
        self.date = date
        self.condition = condition
    }
}

public struct PlanProposal: Codable, Sendable, Hashable, Identifiable {
    public let id: String
    public let kind: ProposalKind
    public let status: ProposalStatus
    /// Both texts are in the trip language and come from the server.
    public let title: String
    public let body: String
    public let createdAt: Date
    public let expiresAt: Date?
    /// The weather behind it.
    public let condition: String
    public let tempC: Double?
    /// The day it is about (the worse one).
    public let day: ProposalDay?
    /// swapDays: the day it trades places with.
    public let otherDay: ProposalDay?
    /// indoorAlternative: the outdoor point it replaces; removeExcursion: the trip it takes out.
    public let place: PlaceSummary?
    /// indoorAlternative: up to three indoor places, best first.
    public let alternatives: [PlaceSummary]
    /// The plan item the proposal is about, when it is about one.
    public let itemID: Int?

    public init(id: String, kind: ProposalKind, status: ProposalStatus = .proposed, title: String, body: String,
                createdAt: Date, expiresAt: Date?, condition: String, tempC: Double? = nil,
                day: ProposalDay? = nil, otherDay: ProposalDay? = nil, place: PlaceSummary? = nil,
                alternatives: [PlaceSummary] = [], itemID: Int? = nil) {
        self.id = id
        self.kind = kind
        self.status = status
        self.title = title
        self.body = body
        self.createdAt = createdAt
        self.expiresAt = expiresAt
        self.condition = condition
        self.tempC = tempC
        self.day = day
        self.otherDay = otherDay
        self.place = place
        self.alternatives = alternatives
        self.itemID = itemID
    }

    public var isOpen: Bool { status == .proposed }
}

public extension Collection where Element == PlanProposal {
    /// The "it rains now" suggestion shown as the banner of a day (the slot of the Today screen).
    func rainBanner(forDay dayID: Int) -> PlanProposal? {
        first { $0.isOpen && $0.kind == .indoorAlternative && $0.day?.dayID == dayID }
    }

    /// Suggestions about the plan as a whole (swap days, take the mountain trip out): they live on
    /// the trip overview, not on a day.
    var planLevel: [PlanProposal] {
        filter { $0.isOpen && $0.kind != .indoorAlternative }
    }
}

// MARK: - Best time to visit

/// What a tourist should know before going to the mountains: storm | wind | cold | wet.
public struct SafetyWarning: Codable, Sendable, Hashable, Identifiable {
    public var id: String { code }
    public let code: String
    /// In the trip / request language.
    public let text: String

    public init(code: String, text: String) {
        self.code = code
        self.text = text
    }
}

public struct BestDay: Codable, Sendable, Hashable, Identifiable {
    public var id: String { date }
    /// yyyy-MM-dd.
    public let date: String
    /// Day of the trip, when the date belongs to one (0-based).
    public let dayIndex: Int?
    public let condition: String
    /// Weather score of the place that day, 0...1.
    public let score: Double
    public let warnings: [SafetyWarning]

    public init(date: String, dayIndex: Int?, condition: String, score: Double, warnings: [SafetyWarning]) {
        self.date = date
        self.dayIndex = dayIndex
        self.condition = condition
        self.score = score
        self.warnings = warnings
    }
}

public struct BestHours: Codable, Sendable, Hashable {
    /// Minutes from midnight, Asia/Almaty.
    public let startMinute: Int
    public let endMinute: Int
    /// "hourly": from the hourly forecast; "estimate": from the day's forecast only.
    public let source: String

    public init(startMinute: Int, endMinute: Int, source: String) {
        self.startMinute = startMinute
        self.endMinute = endMinute
        self.source = source
    }

    public var isEstimate: Bool { source != "hourly" }

    /// "14:00–15:00", always 24-hour like the opening hours of the card.
    public var label: String {
        "\(Self.clock(startMinute))–\(Self.clock(endMinute))"
    }

    static func clock(_ minutes: Int) -> String {
        let m = ((minutes % 1440) + 1440) % 1440
        return String(format: "%02d:%02d", m / 60, m % 60)
    }
}

/// "Лучшее время для визита", the weather part: the best day and the best hours of it. Crowds join
/// in phase 5.
public struct BestTime: Codable, Sendable, Hashable {
    public let bestDay: BestDay?
    public let hours: BestHours?
    public let days: [BestDay]
    /// True when the days are the trip's; false when it is the next week.
    public let fromTrip: Bool
    /// False when no forecast is available yet.
    public let forecast: Bool

    public init(bestDay: BestDay?, hours: BestHours?, days: [BestDay], fromTrip: Bool, forecast: Bool) {
        self.bestDay = bestDay
        self.hours = hours
        self.days = days
        self.fromTrip = fromTrip
        self.forecast = forecast
    }

    /// Worth drawing: there is a day to recommend, or something to warn about.
    public var hasContent: Bool { bestDay != nil }
}

// MARK: - Notifications

/// Where the "tell me about the weather" permission stands.
public enum NotificationStatus: Sendable, Equatable {
    case unknown
    case notDetermined
    case denied
    case authorized
}

// MARK: - Analytics

public extension AnalyticsEvent {
    /// A suggestion was put in front of the tourist (counted once per proposal).
    static func proposalShown(kind: ProposalKind) -> AnalyticsEvent {
        .init("proposal_shown", ["kind": kind.rawValue])
    }

    /// "Принято" is the weather metric of SSOT §11: the share of accepted proposals (target ≥ 30%).
    static func proposalAccepted(kind: ProposalKind) -> AnalyticsEvent {
        .init("proposal_accepted", ["kind": kind.rawValue])
    }

    static func proposalDeclined(kind: ProposalKind) -> AnalyticsEvent {
        .init("proposal_declined", ["kind": kind.rawValue])
    }

    /// The tourist opened a weather push.
    static func pushOpened(kind: String?) -> AnalyticsEvent {
        .init("push_opened", ["kind": kind ?? "unknown"])
    }

    static func notificationsAnswered(granted: Bool) -> AnalyticsEvent {
        .init("notifications_answered", ["granted": "\(granted)"])
    }

    static func bestTimeShown(hasWarnings: Bool) -> AnalyticsEvent {
        .init("best_time_shown", ["warnings": "\(hasWarnings)"])
    }
}
