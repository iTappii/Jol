import Foundation
import Testing
@testable import JoLDomain

private func place(_ id: Int) -> PlaceSummary {
    PlaceSummary(id: id, slug: "p\(id)", name: "P\(id)", category: .museum, weatherType: .indoor, segment: .mid,
                 coordinate: Coordinate(latitude: 43.2, longitude: 76.9), avgCheckKZT: nil, entryPriceKZT: 0,
                 isOpenNow: true, isDayTrip: false, rating: nil, photoURL: nil, distanceMeters: nil)
}

private func proposal(_ id: String, _ kind: ProposalKind, status: ProposalStatus = .proposed,
                      dayID: Int? = nil) -> PlanProposal {
    PlanProposal(
        id: id, kind: kind, status: status, title: "t", body: "b", createdAt: .now, expiresAt: nil,
        condition: "rain",
        day: dayID.map { ProposalDay(dayID: $0, index: 0, date: "2026-11-20", condition: "rain") },
        alternatives: [place(1)]
    )
}

@Suite struct WeatherTests {
    @Test func kindsAndStatusesUseTheServersNames() {
        #expect(ProposalKind(rawValue: "swap_days") == .swapDays)
        #expect(ProposalKind(rawValue: "indoor_alternative") == .indoorAlternative)
        #expect(ProposalKind(rawValue: "remove_excursion") == .removeExcursion)
        #expect(ProposalKind(rawValue: "swap") == nil)
        #expect(ProposalStatus(rawValue: "proposed") == .proposed)
        #expect(ProposalStatus(rawValue: "expired") == .expired)
    }

    @Test func rainBannerIsTheOpenIndoorSuggestionOfThatDay() {
        let list = [
            proposal("a", .swapDays, dayID: 10),
            proposal("b", .indoorAlternative, dayID: 11),
            proposal("c", .indoorAlternative, dayID: 10),
        ]
        #expect(list.rainBanner(forDay: 10)?.id == "c")
        #expect(list.rainBanner(forDay: 11)?.id == "b")
        #expect(list.rainBanner(forDay: 12) == nil)
        let answered = [proposal("d", .indoorAlternative, status: .declined, dayID: 10)]
        #expect(answered.rainBanner(forDay: 10) == nil)
    }

    @Test func planLevelSuggestionsAreSwapsAndStormsOnly() {
        let list = [
            proposal("a", .swapDays, dayID: 10),
            proposal("b", .indoorAlternative, dayID: 10),
            proposal("c", .removeExcursion, dayID: 11),
            proposal("d", .swapDays, status: .accepted, dayID: 12),
        ]
        #expect(list.planLevel.map(\.id) == ["a", "c"])
        #expect([PlanProposal]().planLevel.isEmpty)
    }

    @Test func hoursAreShownAs24HourClockTimes() {
        let hours = BestHours(startMinute: 14 * 60, endMinute: 15 * 60 + 30, source: "hourly")
        #expect(hours.label == "14:00–15:30")
        #expect(!hours.isEstimate)
        #expect(BestHours(startMinute: 480, endMinute: 660, source: "estimate").isEstimate)
        #expect(BestHours(startMinute: 480, endMinute: 660, source: "estimate").label == "08:00–11:00")
        // past midnight stays a clock time
        #expect(BestHours(startMinute: 23 * 60, endMinute: 25 * 60, source: "hourly").label == "23:00–01:00")
    }

    @Test func bestTimeIsWorthDrawingOnlyWithADay() {
        let none = BestTime(bestDay: nil, hours: nil, days: [], fromTrip: false, forecast: false)
        #expect(!none.hasContent)
        let day = BestDay(date: "2026-11-20", dayIndex: 1, condition: "clear", score: 1,
                          warnings: [SafetyWarning(code: "wind", text: "Strong wind")])
        let some = BestTime(bestDay: day, hours: nil, days: [day], fromTrip: true, forecast: true)
        #expect(some.hasContent)
        #expect(day.warnings.first?.id == "wind")
        #expect(day.id == "2026-11-20")
    }

    @Test func weatherEventsCarryTheMetricsOfThePhase() {
        #expect(AnalyticsEvent.proposalShown(kind: .swapDays) == AnalyticsEvent("proposal_shown", ["kind": "swap_days"]))
        #expect(AnalyticsEvent.proposalAccepted(kind: .indoorAlternative).name == "proposal_accepted")
        #expect(AnalyticsEvent.proposalDeclined(kind: .removeExcursion).properties["kind"] == "remove_excursion")
        #expect(AnalyticsEvent.pushOpened(kind: nil).properties["kind"] == "unknown")
        #expect(AnalyticsEvent.notificationsAnswered(granted: true).properties["granted"] == "true")
        #expect(AnalyticsEvent.bestTimeShown(hasWarnings: false).properties["warnings"] == "false")
    }

    @Test func aProposalRoundTripsThroughJSONForTheCache() throws {
        let original = proposal("x", .swapDays, dayID: 10)
        let data = try JSONEncoder().encode(original)
        #expect(try JSONDecoder().decode(PlanProposal.self, from: data) == original)
    }
}
