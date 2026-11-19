import Foundation
import JoLDomain

// Phase 4: weather proposals, "best time to visit" and the push token.

/// What the server said to "accept this suggestion".
public enum ProposalOutcome: Sendable {
    /// Done: the whole trip as it is now.
    case applied(Trip)
    /// 409: the plan changed since, or the suggestion was answered / expired (`code` says which).
    case gone(code: String, message: String)
    /// 422: it does not fit any more.
    case rejected(code: String, message: String)
}

extension JoLAPIClient {
    /// What the weather suggests for this trip right now (only open suggestions).
    public func proposals(tripID: String) async throws -> [PlanProposal] {
        switch try await client.listProposals(path: .init(trip_id: tripID)) {
        case .ok(let ok):
            return try WireBridge.decode(WireProposalList.self, from: try ok.body.json).items.map(\.domain)
        case .notFound:
            throw APIError.notFound
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    /// Applies a suggestion in one tap. `alternativePlaceID`: which of the offered indoor places.
    public func acceptProposal(tripID: String, proposalID: String,
                               alternativePlaceID: Int?) async throws -> ProposalOutcome {
        var json: [String: Any] = [:]
        if let alternativePlaceID { json["alternative_place_id"] = alternativePlaceID }
        let body = try WireBridge.request(Components.Schemas.AcceptProposal.self, json)
        switch try await client.acceptProposal(path: .init(trip_id: tripID, proposal_id: proposalID),
                                               body: .json(body)) {
        case .ok(let ok):
            return .applied(try WireBridge.decode(WireTrip.self, from: try ok.body.json).domain)
        case .notFound:
            throw APIError.notFound
        case .conflict(let problem):
            let wire = try? WireBridge.decode(WireProblem.self, from: try problem.body.json)
            return .gone(code: wire?.code ?? "proposal_gone", message: wire?.detail ?? "")
        case .unprocessableContent(let problem):
            let wire = try? WireBridge.decode(WireProblem.self, from: try problem.body.json)
            return .rejected(code: wire?.code ?? "does_not_fit", message: wire?.detail ?? "")
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    /// "Not now": the plan stays and the same drop is not offered again.
    public func declineProposal(tripID: String, proposalID: String) async throws {
        switch try await client.declineProposal(path: .init(trip_id: tripID, proposal_id: proposalID)) {
        case .noContent:
            return
        case .notFound:
            throw APIError.notFound
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    /// The best day and hours for a place by the weather; inside a trip when `tripID` is given.
    public func bestTime(placeID: Int, tripID: String?, language: AppLanguage) async throws -> BestTime {
        let output = try await client.getBestTime(
            path: .init(place_id: placeID),
            query: .init(trip_id: tripID, lang: Components.Schemas.Language(rawValue: language.rawValue))
        )
        switch output {
        case .ok(let ok):
            return try WireBridge.decode(WireBestTime.self, from: try ok.body.json).domain
        case .notFound:
            throw APIError.notFound
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    /// Registers this device for the evening push (needs an account).
    public func setPushToken(_ token: String) async throws {
        let body = try WireBridge.request(Components.Schemas.PushTokenIn.self, ["token": token])
        switch try await client.setPushToken(body: .json(body)) {
        case .noContent:
            return
        case .unauthorized:
            throw APIError.unauthorized
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    public func clearPushToken() async throws {
        switch try await client.clearPushToken() {
        case .noContent:
            return
        case .unauthorized:
            throw APIError.unauthorized
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }
}
