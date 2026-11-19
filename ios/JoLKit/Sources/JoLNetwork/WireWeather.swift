import Foundation
import JoLDomain

// Wire format of phase 4 (weather proposals, best time). Decoded from the generated types' JSON, like
// the trip; see WireBridge.

struct WireProposalDay: Decodable {
    let dayId: Int
    let index: Int
    let date: String?
    let condition: String

    var domain: ProposalDay { ProposalDay(dayID: dayId, index: index, date: date, condition: condition) }
}

struct WireProposal: Decodable {
    let id: String
    let kind: String
    let status: String
    let title: String
    let body: String
    let createdAt: Date
    let expiresAt: Date?
    let condition: String
    let tempC: Double?
    let day: WireProposalDay?
    let otherDay: WireProposalDay?
    let place: WirePlace?
    let alternatives: [WirePlace]
    let itemId: Int?

    var domain: PlanProposal {
        PlanProposal(
            id: id, kind: ProposalKind(rawValue: kind) ?? .swapDays,
            status: ProposalStatus(rawValue: status) ?? .proposed, title: title, body: body,
            createdAt: createdAt, expiresAt: expiresAt, condition: condition, tempC: tempC,
            day: day?.domain, otherDay: otherDay?.domain, place: place?.domain,
            alternatives: alternatives.map(\.domain), itemID: itemId
        )
    }
}

struct WireProposalList: Decodable {
    let items: [WireProposal]
}

struct WireSafetyWarning: Decodable {
    let code: String
    let text: String
}

struct WireBestDay: Decodable {
    let date: String
    let dayIndex: Int?
    let condition: String
    let score: Double
    let warnings: [WireSafetyWarning]

    var domain: BestDay {
        BestDay(date: date, dayIndex: dayIndex, condition: condition, score: score,
                warnings: warnings.map { SafetyWarning(code: $0.code, text: $0.text) })
    }
}

struct WireBestHours: Decodable {
    let startMinute: Int
    let endMinute: Int
    let source: String
}

struct WireBestTime: Decodable {
    let bestDay: WireBestDay?
    let hours: WireBestHours?
    let days: [WireBestDay]
    let fromTrip: Bool
    let forecast: Bool

    var domain: BestTime {
        BestTime(
            bestDay: bestDay?.domain,
            hours: hours.map { BestHours(startMinute: $0.startMinute, endMinute: $0.endMinute, source: $0.source) },
            days: days.map(\.domain), fromTrip: fromTrip, forecast: forecast
        )
    }
}
