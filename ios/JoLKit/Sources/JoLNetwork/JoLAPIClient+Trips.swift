import Foundation
import JoLDomain

// Phase 2: trips. Auth headers (account Bearer vs anonymous `Trip <token>`) are added by the
// middleware, so these calls carry no credentials themselves.

extension JoLAPIClient {
    public func generateTrip(_ draft: TripDraft, language: AppLanguage) async throws -> Trip {
        let request = try WireBridge.request(Components.Schemas.TripRequest.self,
                                             Self.requestBody(draft, language: language))
        switch try await client.generateTrip(body: .json(request)) {
        case .ok(let ok):
            return try WireBridge.decode(WireTrip.self, from: try ok.body.json).domain
        case .tooManyRequests:
            throw APIError.rateLimited
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    public func trip(id: String) async throws -> Trip {
        switch try await client.getTrip(path: .init(trip_id: id)) {
        case .ok(let ok):
            return try WireBridge.decode(WireTrip.self, from: try ok.body.json).domain
        case .notFound:
            throw APIError.notFound
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    /// Attaches an anonymous trip to the signed-in account.
    public func claimTrip(id: String, token: String) async throws -> Trip {
        let body = try WireBridge.request(Components.Schemas.ClaimRequest.self, ["claim_token": token])
        switch try await client.claimTrip(path: .init(trip_id: id), body: .json(body)) {
        case .ok(let ok):
            return try WireBridge.decode(WireTrip.self, from: try ok.body.json).domain
        case .unauthorized:
            throw APIError.unauthorized
        case .notFound:
            throw APIError.notFound
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    public func myTrips() async throws -> [TripSummary] {
        switch try await client.listTrips() {
        case .ok(let ok):
            let list = try WireBridge.decode(WireTripList.self, from: try ok.body.json)
            return list.items.map {
                TripSummary(id: $0.id, createdAt: $0.createdAt, daysCount: $0.daysCount,
                            startDate: $0.startDate,
                            segment: BudgetSegment(rawValue: $0.segment) ?? .mid, itemsCount: $0.itemsCount)
            }
        case .unauthorized:
            throw APIError.unauthorized
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    public func deleteTrip(id: String) async throws {
        switch try await client.deleteTrip(path: .init(trip_id: id)) {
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

    static func requestBody(_ draft: TripDraft, language: AppLanguage) -> [String: Any] {
        var body: [String: Any] = [
            "days": draft.days,
            "currency": draft.currency.rawValue,
            "language": language.rawValue,
            "top_route": draft.topRoute,
        ]
        if let start = draft.startDate {
            body["start_date"] = TripDraft.isoDay.string(from: start)
        }
        if let segment = draft.segment {
            body["budget"] = ["segment": segment.rawValue]
        } else if let amount = draft.budgetAmount, amount > 0 {
            body["budget"] = [
                "amount": amount,
                "per": draft.budgetScope.rawValue,
                "includes_lodging": draft.includesLodging,
            ] as [String: Any]
        }
        if draft.topRoute { return body }

        body["lodging_mode"] = draft.lodgingMode.rawValue
        switch draft.lodgingMode {
        case .booked:
            body["stays"] = draft.stays.compactMap { stay -> [String: Any]? in
                guard let price = stay.pricePerNight, price > 0 else { return nil }
                var item: [String: Any] = ["price_per_night": price]
                let address = stay.address.trimmingCharacters(in: .whitespacesAndNewlines)
                if !address.isEmpty { item["address"] = address }
                return item
            }
        case .suggest:
            if let price = draft.stays.first?.pricePerNight, price > 0 {
                body["stays"] = [["price_per_night": price]]
            }
        case .ignore:
            break
        }
        body["place_ids"] = draft.placeIDs
        body["dish_ids"] = draft.dishIDs
        body["styles"] = draft.styles.map(\.rawValue).sorted()
        body["quiet"] = draft.styles.contains(.quiet)
        body["pace"] = draft.pace.rawValue
        body["transport"] = draft.transport.rawValue
        return body
    }
}
