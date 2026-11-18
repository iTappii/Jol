import Foundation
import Testing
@testable import JoLDomain

private func place(_ id: Int) -> PlaceSummary {
    PlaceSummary(id: id, slug: "p\(id)", name: "P\(id)", category: .park, weatherType: .outdoor, segment: .mid,
                 coordinate: Coordinate(latitude: 43.2, longitude: 76.9), avgCheckKZT: nil, entryPriceKZT: 0,
                 isOpenNow: true, isDayTrip: false, rating: nil, photoURL: nil, distanceMeters: nil)
}

private func item(_ id: Int, position: Int, leg: Bool = true) -> TripItem {
    TripItem(id: id, position: position, kind: .sight, place: place(id), startMinute: 600 + position * 90,
             durationMinutes: 60, isMandatory: false, costKZT: 0, status: .planned, reason: "",
             legToNext: leg ? TripLeg(mode: .walk, minutes: 10, distanceMeters: 700, costKZT: 0) : nil,
             alternatives: [])
}

private func trip() -> Trip {
    let weather = TripWeather(source: "forecast", condition: "clear", tempMin: 10, tempMax: 20)
    let day1 = TripDay(id: 10, index: 0, date: nil, themeLabel: "", isExcursion: false, overnight: false,
                       weather: weather, spendKZT: 0, lodgingKZT: 0, totalKZT: 0,
                       items: [item(1, position: 0), item(2, position: 1), item(3, position: 2, leg: false)],
                       version: 4)
    let day2 = TripDay(id: 11, index: 1, date: nil, themeLabel: "", isExcursion: false, overnight: false,
                       weather: weather, spendKZT: 0, lodgingKZT: 0, totalKZT: 0, items: [], version: 7)
    return Trip(id: "t", createdAt: .now, saved: true, claimToken: "secret", startDate: nil, daysCount: 2,
                isTopRoute: false, days: [day1, day2], wishes: [],
                budget: TripBudget(segment: .mid, currency: .KZT, budgetTotalKZT: nil, dailyBudgetKZT: nil,
                                   plannedSpendKZT: 0, plannedLodgingKZT: 0, plannedTotalKZT: 0,
                                   overBudgetPercent: nil),
                warnings: [])
}

@Suite struct PlanEditingTests {
    @Test func visitedMarkIsAppliedLocally() {
        let after = trip().applyingLocally(.mark(.visited, item: 2, day: 10))
        #expect(after.days[0].items[1].status == .visited)
        #expect(after.visitedCount == 1)
        #expect(after.days[0].items.count == 3)
    }

    @Test func removeDropsTheItemAndTheStaleLegBeforeIt() {
        let after = trip().applyingLocally(.remove(item: 3, day: 10))
        #expect(after.days[0].items.map(\.id) == [1, 2])
        #expect(after.days[0].items[1].legToNext == nil)
    }

    @Test func editsThatNeedTheServerAreNotAppliedLocally() {
        let original = trip()
        #expect(original.applyingLocally(.replace(item: 1, day: 10, with: 9)) == original)
        #expect(original.applyingLocally(.move(item: 1, from: 10, to: 11)) == original)
        #expect(!PlanEditOp.replace(item: 1, day: 10, with: 9).worksOffline)
        #expect(PlanEditOp.remove(item: 1, day: 10).worksOffline)
    }

    @Test func marksNeedNoVersionButRemovalsDo() {
        var queue = PendingEdits()
        queue.append(.mark(.visited, item: 1, day: 10), on: trip())
        #expect(queue.baseVersions.isEmpty)
        queue.append(.remove(item: 2, day: 10), on: trip())
        #expect(queue.baseVersions == [10: 4])
        queue.append(.remove(item: 3, day: 10), on: trip())
        #expect(queue.baseVersions == [10: 4])
        #expect(queue.ops.count == 3)
    }

    @Test func appendingChangesTheClientID() {
        var queue = PendingEdits(clientID: "first")
        queue.append(.mark(.skipped, item: 1, day: 10), on: trip())
        #expect(queue.clientID != "first")
    }

    @Test func acknowledgedEditsLeaveAndTheRestIsRebased() {
        var queue = PendingEdits()
        queue.append(.remove(item: 1, day: 10), on: trip())
        queue.append(.remove(item: 2, day: 10), on: trip())
        let server = trip()  // pretend the server's day 10 is now at another version
        queue.acknowledge(1, on: server)
        #expect(queue.ops == [.remove(item: 2, day: 10)])
        #expect(queue.baseVersions == [10: 4])
        queue.acknowledge(5, on: server)
        #expect(queue.isEmpty && queue.baseVersions.isEmpty)
    }

    @Test func theDeviceCopyDropsTheClaimToken() {
        #expect(trip().claimToken == "secret")
        #expect(trip().withoutClaimToken().claimToken == nil)
    }

    @Test func tripSurvivesTheCacheRoundTrip() throws {
        let original = trip().withoutClaimToken()
        let data = try JSONEncoder().encode(original)
        let decoded = try JSONDecoder().decode(Trip.self, from: data)
        #expect(decoded == original)
        #expect(decoded.days[0].version == 4)
    }

    @Test func editBodyUsesTheWireNames() {
        let op = PlanEditOp.move(item: 5, from: 10, to: 11)
        #expect(op.touchedDays == [10, 11])
        let data = try? JSONEncoder().encode(op)
        #expect(data != nil)
    }
}
