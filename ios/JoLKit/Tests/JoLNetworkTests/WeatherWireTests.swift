import Foundation
import JoLDomain
import Testing
@testable import JoLNetwork

/// The wire structs read what the server really sends. The samples were produced by the server's own
/// response schemas (`ProposalList`, `BestTimeOut`), then dates are as the generated client re-encodes
/// them (no fractional seconds).
private enum Sample {
    static let proposals = #"""
{
  "items": [
    {
      "id": "11111111-1111-1111-1111-111111111111",
      "kind": "swap_days",
      "status": "proposed",
      "title": "Rain tomorrow — swap day 1 and day 2?",
      "body": "body",
      "created_at": "2026-11-19T03:46:08Z",
      "expires_at": "2026-11-19T03:46:08Z",
      "condition": "rain",
      "temp_c": null,
      "day": {
        "day_id": 5,
        "index": 0,
        "date": "2026-11-20",
        "condition": "rain"
      },
      "other_day": {
        "day_id": 6,
        "index": 1,
        "date": "2026-11-21",
        "condition": "clear"
      },
      "score_now": 0.1,
      "score_after": 0.9,
      "place": null,
      "alternatives": [],
      "item_id": null
    },
    {
      "id": "22222222-2222-2222-2222-222222222222",
      "kind": "indoor_alternative",
      "status": "proposed",
      "title": "It is raining",
      "body": "b",
      "created_at": "2026-11-19T03:46:08Z",
      "expires_at": null,
      "condition": "rain",
      "temp_c": 9.5,
      "day": {
        "day_id": 5,
        "index": 0,
        "date": null,
        "condition": "rain"
      },
      "other_day": null,
      "score_now": null,
      "score_after": null,
      "place": {
        "id": 1,
        "slug": "p1",
        "name": "Park",
        "category": "museum",
        "weather_type": "outdoor",
        "segment": "mid",
        "lat": 43.25,
        "lon": 76.95,
        "avg_check_kzt": null,
        "entry_price_kzt": null,
        "is_open_now": null,
        "is_day_trip": false,
        "rating": null,
        "photo_url": null,
        "distance_m": null
      },
      "alternatives": [
        {
          "id": 2,
          "slug": "p2",
          "name": "Museum",
          "category": "museum",
          "weather_type": "indoor",
          "segment": "mid",
          "lat": 43.25,
          "lon": 76.95,
          "avg_check_kzt": null,
          "entry_price_kzt": null,
          "is_open_now": null,
          "is_day_trip": false,
          "rating": null,
          "photo_url": null,
          "distance_m": null
        },
        {
          "id": 3,
          "slug": "p3",
          "name": "Gallery",
          "category": "museum",
          "weather_type": "indoor",
          "segment": "mid",
          "lat": 43.25,
          "lon": 76.95,
          "avg_check_kzt": null,
          "entry_price_kzt": null,
          "is_open_now": null,
          "is_day_trip": false,
          "rating": null,
          "photo_url": null,
          "distance_m": null
        }
      ],
      "item_id": 77
    }
  ]
}
"""#
    static let best = #"""
{
  "best_day": {
    "date": "2026-11-21",
    "day_index": 1,
    "condition": "clear",
    "score": 1.0,
    "warnings": [
      {
        "code": "wind",
        "text": "Strong wind"
      }
    ]
  },
  "hours": {
    "start_minute": 840,
    "end_minute": 900,
    "source": "hourly"
  },
  "days": [
    {
      "date": "2026-11-21",
      "day_index": 1,
      "condition": "clear",
      "score": 1.0,
      "warnings": []
    }
  ],
  "from_trip": true,
  "forecast": true
}
"""#
    static let bestEmpty = #"""
{
  "best_day": null,
  "hours": null,
  "days": [],
  "from_trip": false,
  "forecast": false
}
"""#
}

private func decoder() -> JSONDecoder {
    let d = JSONDecoder()
    d.keyDecodingStrategy = .convertFromSnakeCase
    d.dateDecodingStrategy = .iso8601
    return d
}

@Suite struct WeatherWireTests {
    @Test func theServersProposalsDecode() throws {
        let list = try decoder().decode(WireProposalList.self, from: Data(Sample.proposals.utf8)).items.map(\.domain)
        #expect(list.count == 2)
        let swap = list[0]
        #expect(swap.kind == .swapDays && swap.status == .proposed)
        #expect(swap.day == ProposalDay(dayID: 5, index: 0, date: "2026-11-20", condition: "rain"))
        #expect(swap.otherDay?.dayID == 6 && swap.otherDay?.condition == "clear")
        #expect(swap.title.hasPrefix("Rain tomorrow"))
        #expect(swap.expiresAt != nil && swap.place == nil && swap.alternatives.isEmpty)
        let rain = list[1]
        #expect(rain.kind == .indoorAlternative && rain.itemID == 77 && rain.tempC == 9.5)
        #expect(rain.expiresAt == nil && rain.day?.date == nil)
        #expect(rain.place?.name == "Park" && rain.alternatives.map(\.name) == ["Museum", "Gallery"])
        #expect(rain.alternatives.allSatisfy { $0.weatherType == .indoor })
        #expect(list.rainBanner(forDay: 5)?.id == rain.id)
        #expect(list.planLevel.map(\.id) == [swap.id])
    }

    @Test func theServersBestTimeDecodes() throws {
        let best = try decoder().decode(WireBestTime.self, from: Data(Sample.best.utf8)).domain
        #expect(best.hasContent && best.fromTrip && best.forecast)
        #expect(best.bestDay?.dayIndex == 1 && best.bestDay?.warnings.first?.code == "wind")
        #expect(best.hours?.label == "14:00–15:00" && best.hours?.isEstimate == false)
        #expect(best.days.count == 1)
        let empty = try decoder().decode(WireBestTime.self, from: Data(Sample.bestEmpty.utf8)).domain
        #expect(!empty.hasContent && empty.hours == nil && !empty.forecast && empty.days.isEmpty)
    }
}
