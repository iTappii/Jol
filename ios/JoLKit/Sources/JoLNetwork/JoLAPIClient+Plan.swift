import Foundation
import JoLDomain

// Phase 3: editing the plan and getting there.

/// What the server said to a batch of edits.
public enum EditOutcome: Sendable {
    case applied(Trip)
    /// 409: the plan moved on after the version the edits were made on.
    case versionConflict
    /// 422: not allowed or does not fit; `message` is in the trip language.
    case rejected(code: String, message: String)
}

extension JoLAPIClient {
    public func edit(tripID: String, clientID: String, ops: [PlanEditOp],
                     baseVersions: [Int: Int]) async throws -> EditOutcome {
        let body = try WireBridge.request(Components.Schemas.EditBatch.self, [
            "client_id": clientID,
            "base_versions": baseVersions.sorted { $0.key < $1.key }.map { ["day_id": $0.key, "version": $0.value] },
            "ops": ops.map(Self.opBody),
        ])
        switch try await client.editPlan(path: .init(trip_id: tripID), body: .json(body)) {
        case .ok(let ok):
            return .applied(try WireBridge.decode(WireTrip.self, from: try ok.body.json).domain)
        case .notFound:
            throw APIError.notFound
        case .conflict:
            return .versionConflict
        case .unprocessableContent(let problem):
            let wire = try? WireBridge.decode(WireProblem.self, from: try problem.body.json)
            return .rejected(code: wire?.code ?? "bad_request", message: wire?.detail ?? "")
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    public func replacements(tripID: String, itemID: Int) async throws -> [PlaceReplacement] {
        switch try await client.getReplacements(path: .init(trip_id: tripID, item_id: itemID)) {
        case .ok(let ok):
            let list = try WireBridge.decode(WireReplacementList.self, from: try ok.body.json)
            return list.items.map {
                PlaceReplacement(place: $0.place.domain, costKZT: $0.costKzt, costDeltaKZT: $0.costDeltaKzt,
                                 distanceMeters: $0.distanceM, sameCategory: $0.sameCategory)
            }
        case .notFound:
            throw APIError.notFound
        case .unprocessableContent:
            return []
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    /// Route from a point to a place. `mode` is walk | transit | taxi | car.
    public func directions(from origin: Coordinate, toPlace placeID: Int, mode: String,
                           segment: BudgetSegment) async throws -> Directions {
        let query = Operations.getDirections.Input.Query(
            from_lat: origin.latitude, from_lon: origin.longitude, to_place_id: placeID,
            mode: mode, segment: segment.rawValue)
        switch try await client.getDirections(query: query) {
        case .ok(let ok):
            return try WireBridge.decode(WireDirections.self, from: try ok.body.json).domain
        case .notFound:
            throw APIError.notFound
        case .tooManyRequests:
            throw APIError.rateLimited
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    static func opBody(_ op: PlanEditOp) -> [String: Any] {
        var body: [String: Any] = ["op": op.kind.rawValue, "day_id": op.dayID]
        if let id = op.itemID { body["item_id"] = id }
        if let id = op.placeID { body["place_id"] = id }
        if let id = op.toDayID { body["to_day_id"] = id }
        if let mode = op.mode { body["mode"] = mode.rawValue }
        if let segment = op.segment { body["segment"] = segment.rawValue }
        if let status = op.status { body["status"] = status.rawValue }
        return body
    }
}
