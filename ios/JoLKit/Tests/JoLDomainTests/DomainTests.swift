import Foundation
import Testing
@testable import JoLDomain

private let medeu = Coordinate(latitude: 43.157500, longitude: 77.058700)

private func place(
    id: Int = 1, weather: WeatherType = .outdoor, segment: BudgetSegment? = .mid,
    open: Bool? = true, name: String = "Medeu"
) -> PlaceSummary {
    PlaceSummary(id: id, slug: "p\(id)", name: name, category: .activity, weatherType: weather,
                 segment: segment, coordinate: medeu, avgCheckKZT: nil, entryPriceKZT: 2500,
                 isOpenNow: open, isDayTrip: false, rating: nil, photoURL: nil, distanceMeters: nil)
}

@Suite struct NavigatorLinksTests {
    @Test func appleMapsUsesUniversalLink() {
        let link = NavigatorLinks.link(for: .apple, to: medeu, name: "Medeu")
        #expect(link.app.host() == "maps.apple.com")
        #expect(link.app.absoluteString.contains("daddr=43.157500,77.058700"))
        #expect(link.app.absoluteString.contains("dirflg=w"))
    }

    @Test func twoGisUsesLonLatOrder() {
        let link = NavigatorLinks.link(for: .dgis, to: medeu, name: "Medeu", mode: .driving)
        #expect(link.app.absoluteString == "dgis://2gis.ru/routeSearch/rsType/car/to/77.058700,43.157500")
        #expect(link.web.host() == "2gis.kz")
    }

    @Test func googleHasAppAndWebFallback() {
        let link = NavigatorLinks.link(for: .google, to: medeu, name: "Medeu", mode: .transit)
        #expect(link.app.scheme == "comgooglemaps")
        #expect(link.app.absoluteString.contains("directionsmode=transit"))
        #expect(link.web.absoluteString.hasPrefix("https://www.google.com/maps/dir/"))
    }
}

@Suite struct PriceFormatterTests {
    let rates: [Currency: Double] = [.KZT: 1, .USD: 500, .EUR: 540, .RUB: 6]

    @Test func tengeIsShownAsIs() {
        let f = PriceFormatter(currency: .KZT, kztPerUnit: rates, locale: Locale(identifier: "en_US"))
        #expect(f.format(kzt: 2500) == "2,500 ₸")
    }

    @Test func convertsAndRounds() {
        let f = PriceFormatter(currency: .USD, kztPerUnit: rates, locale: Locale(identifier: "en_US"))
        #expect(f.format(kzt: 2500) == "≈ $5")
        #expect(f.format(kzt: 12_600) == "≈ $25")
    }

    @Test func unknownRateFallsBackToTenge() {
        let f = PriceFormatter(currency: .EUR, kztPerUnit: [:], locale: Locale(identifier: "en_US"))
        #expect(f.format(kzt: 1000) == "1,000 ₸")
    }
}

@Suite struct PlaceFilterTests {
    @Test func indoorKeepsMixedPlaces() {
        let filter = PlaceFilter(weatherType: .indoor)
        #expect(filter.matches(place(weather: .indoor)))
        #expect(filter.matches(place(weather: .mixed)))
        #expect(!filter.matches(place(weather: .outdoor)))
    }

    @Test func segmentOpenNowAndQuery() {
        #expect(!PlaceFilter(segment: .economy).matches(place(segment: .mid)))
        #expect(!PlaceFilter(openNow: true).matches(place(open: nil)))
        #expect(PlaceFilter(query: "med").matches(place(name: "Медеу Medeu")))
        #expect(PlaceFilter().isEmpty)
    }
}

@Suite struct SettingsTests {
    @Test func preferredLanguage() {
        #expect(AppLanguage.fromPreferred(["ru-KZ"]) == .ru)
        #expect(AppLanguage.fromPreferred(["kk-KZ"]) == .ru)
        #expect(AppLanguage.fromPreferred(["de-DE"]) == .en)
        #expect(AppLanguage.fromPreferred([]) == .en)
    }

    @Test func styleURLCarriesLanguage() {
        let config = AppConfig(styleURL: URL(string: "https://api.jol.kz/v1/map/style.json")!,
                               center: medeu, zoom: 11, offlineRegions: [], kztPerUnit: [:])
        #expect(config.styleURL(for: .ru).absoluteString == "https://api.jol.kz/v1/map/style.json?lang=ru")
    }
}

@Suite struct TripDomainTests {
    @Test func formatsMinutesAsClock() {
        #expect(TimeFormat.clock(570) == "09:30")
        #expect(TimeFormat.clock(0) == "00:00")
        #expect(TimeFormat.clock(1290) == "21:30")
    }

    @Test func draftDayLimits() {
        var draft = TripDraft()
        draft.days = TripDraft.maxDays
        #expect(draft.isStepAnswered(0))
        draft.days = TripDraft.maxDays + 1
        #expect(!draft.isStepAnswered(0))
    }

    @Test func isoDayRoundTrips() throws {
        let date = try #require(TripDraft.isoDay.date(from: "2026-12-05"))
        #expect(TripDraft.isoDay.string(from: date) == "2026-12-05")
    }
}
