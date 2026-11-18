import Foundation

// Phase 3: editing the plan, getting there, and the offline edit queue.

/// One edit of the plan, as the server's `EditOpIn` (SSOT §4). Raw strings cross the wire.
public struct PlanEditOp: Codable, Sendable, Hashable {
    public enum Kind: String, Codable, Sendable {
        case remove, add, replace, move
        case setStatus = "set_status"
        case setLegMode = "set_leg_mode"
        case setDayMode = "set_day_mode"
        case setSegment = "set_segment"
        case rebuild
    }

    public let kind: Kind
    public let dayID: Int
    public var itemID: Int?
    public var placeID: Int?
    public var toDayID: Int?
    public var mode: TravelMode?
    public var segment: BudgetSegment?
    public var status: TripItemStatus?

    public init(kind: Kind, dayID: Int, itemID: Int? = nil, placeID: Int? = nil, toDayID: Int? = nil,
                mode: TravelMode? = nil, segment: BudgetSegment? = nil, status: TripItemStatus? = nil) {
        self.kind = kind
        self.dayID = dayID
        self.itemID = itemID
        self.placeID = placeID
        self.toDayID = toDayID
        self.mode = mode
        self.segment = segment
        self.status = status
    }

    public static func mark(_ status: TripItemStatus, item: Int, day: Int) -> PlanEditOp {
        .init(kind: .setStatus, dayID: day, itemID: item, status: status)
    }

    public static func remove(item: Int, day: Int) -> PlanEditOp { .init(kind: .remove, dayID: day, itemID: item) }

    public static func replace(item: Int, day: Int, with place: Int) -> PlanEditOp {
        .init(kind: .replace, dayID: day, itemID: item, placeID: place)
    }

    public static func add(place: Int, day: Int) -> PlanEditOp { .init(kind: .add, dayID: day, placeID: place) }

    public static func move(item: Int, from day: Int, to target: Int) -> PlanEditOp {
        .init(kind: .move, dayID: day, itemID: item, toDayID: target)
    }

    /// Marks are free and commute with everything: they need no version.
    public var changesPlan: Bool { kind != .setStatus }

    /// What the app can do without the server: no routing or re-planning is needed. Removing a stop
    /// is applied locally right away (the day is tidied by the server once the edit arrives).
    public var worksOffline: Bool { kind == .setStatus || kind == .remove }

    /// Days whose version this edit is made against.
    public var touchedDays: [Int] {
        guard changesPlan else { return [] }
        return [dayID] + (toDayID.map { [$0] } ?? [])
    }
}

/// Edits made without a connection, waiting to be sent as one batch (SSOT §10: accepted by day
/// version). `baseVersions` are the versions the app saw when it made the first edit of each day.
public struct PendingEdits: Codable, Sendable, Equatable {
    public var clientID: String
    public var ops: [PlanEditOp]
    public var baseVersions: [Int: Int]

    public init(clientID: String = UUID().uuidString, ops: [PlanEditOp] = [], baseVersions: [Int: Int] = [:]) {
        self.clientID = clientID
        self.ops = ops
        self.baseVersions = baseVersions
    }

    public var isEmpty: Bool { ops.isEmpty }

    /// Adds an edit made on `trip`. The batch changes, so a retry must not be mistaken for the
    /// one the server may already have applied: it gets a new id.
    public mutating func append(_ op: PlanEditOp, on trip: Trip) {
        for id in op.touchedDays where baseVersions[id] == nil {
            if let day = trip.days.first(where: { $0.id == id }) { baseVersions[id] = day.version }
        }
        ops.append(op)
        clientID = UUID().uuidString
    }

    /// Drops the first `count` edits (sent and accepted) and re-bases the rest on the server's plan.
    public mutating func acknowledge(_ count: Int, on trip: Trip) {
        ops.removeFirst(min(count, ops.count))
        baseVersions = [:]
        for op in ops { for id in op.touchedDays where baseVersions[id] == nil {
            if let day = trip.days.first(where: { $0.id == id }) { baseVersions[id] = day.version }
        } }
        clientID = UUID().uuidString
    }
}

public extension Trip {
    /// The plan as the tourist sees it right after an offline edit. Times and legs of the day are
    /// not recomputed here: the server does that when the edit reaches it.
    func applyingLocally(_ op: PlanEditOp) -> Trip {
        guard op.worksOffline, let dayIndex = days.firstIndex(where: { $0.id == op.dayID }),
              let itemID = op.itemID else { return self }
        var copy = self
        var day = copy.days[dayIndex]
        guard let at = day.items.firstIndex(where: { $0.id == itemID }) else { return self }
        switch op.kind {
        case .setStatus:
            day.items[at].status = op.status ?? .planned
        case .remove:
            day.items.remove(at: at)
            if at > 0 { day.items[at - 1].legToNext = nil }
        default:
            return self
        }
        copy.days[dayIndex] = day
        return copy
    }

    /// The copy kept on the device: the anonymous claim token lives only in the Keychain.
    func withoutClaimToken() -> Trip {
        Trip(id: id, createdAt: createdAt, saved: saved, claimToken: nil, startDate: startDate,
             daysCount: daysCount, isTopRoute: isTopRoute, days: days, wishes: wishes, budget: budget,
             warnings: warnings)
    }

    /// Visited points over all days.
    var visitedCount: Int { days.reduce(0) { $0 + $1.items.filter { $0.status == .visited }.count } }
}

// MARK: - Replacement

public struct PlaceReplacement: Sendable, Hashable, Identifiable {
    public var id: Int { place.id }
    public let place: PlaceSummary
    public let costKZT: Int
    public let costDeltaKZT: Int
    public let distanceMeters: Int
    public let sameCategory: Bool

    public init(place: PlaceSummary, costKZT: Int, costDeltaKZT: Int, distanceMeters: Int, sameCategory: Bool) {
        self.place = place
        self.costKZT = costKZT
        self.costDeltaKZT = costDeltaKZT
        self.distanceMeters = distanceMeters
        self.sameCategory = sameCategory
    }
}

// MARK: - Directions ("Как добраться")

public struct DirectionStep: Sendable, Hashable, Identifiable {
    public let id: Int
    /// walk | ride | drive (the server's step kinds).
    public let kind: String
    public let minutes: Int
    public let distanceMeters: Int?
    public let line: String?
    public let headsign: String?
    public let fromStop: String?
    public let toStop: String?
    public let stops: Int?

    public init(id: Int, kind: String, minutes: Int, distanceMeters: Int?, line: String?, headsign: String?,
                fromStop: String?, toStop: String?, stops: Int?) {
        self.id = id
        self.kind = kind
        self.minutes = minutes
        self.distanceMeters = distanceMeters
        self.line = line
        self.headsign = headsign
        self.fromStop = fromStop
        self.toStop = toStop
        self.stops = stops
    }
}

public struct DirectionOption: Sendable, Hashable, Identifiable {
    public var id: String { mode }
    public let mode: String
    public let minutes: Int
    public let costKZT: Int

    public init(mode: String, minutes: Int, costKZT: Int) {
        self.mode = mode
        self.minutes = minutes
        self.costKZT = costKZT
    }
}

public struct Directions: Sendable, Hashable {
    public let mode: TravelMode
    public let minutes: Int
    public let distanceMeters: Int
    public let costKZT: Int
    /// True when it is an estimate, not a routed answer: the screen says "время примерное".
    public let estimated: Bool
    public let steps: [DirectionStep]
    public let path: [Coordinate]
    public let options: [DirectionOption]
    /// e.g. "no_transit": no city transport goes there, see `options`.
    public let advice: String?

    public init(mode: TravelMode, minutes: Int, distanceMeters: Int, costKZT: Int, estimated: Bool,
                steps: [DirectionStep], path: [Coordinate], options: [DirectionOption], advice: String?) {
        self.mode = mode
        self.minutes = minutes
        self.distanceMeters = distanceMeters
        self.costKZT = costKZT
        self.estimated = estimated
        self.steps = steps
        self.path = path
        self.options = options
        self.advice = advice
    }
}

// MARK: - Analytics

public extension AnalyticsEvent {
    /// "Отмечено посещено" — one of the product metrics (SSOT §11).
    static func pointVisited(placeID: Int, offline: Bool) -> AnalyticsEvent {
        .init("point_visited", ["place_id": "\(placeID)", "offline": "\(offline)"])
    }

    static func planEdited(_ kind: PlanEditOp.Kind) -> AnalyticsEvent {
        .init("plan_edited", ["op": kind.rawValue])
    }

    static func directionsOpened(mode: String, estimated: Bool) -> AnalyticsEvent {
        .init("directions_opened", ["mode": mode, "estimated": "\(estimated)"])
    }

    static func editsSynced(count: Int) -> AnalyticsEvent { .init("edits_synced", ["count": "\(count)"]) }
}
