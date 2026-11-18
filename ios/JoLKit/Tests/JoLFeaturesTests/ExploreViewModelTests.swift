import Foundation
import Testing
@testable import JoLDomain
@testable import JoLFeatures

@MainActor
@Suite struct ExploreViewModelTests {
    @Test func togglesFiltersOnAndOff() {
        let model = ExploreViewModel()
        model.toggle(.indoor)
        #expect(model.filter.weatherType == .indoor)
        model.toggle(.indoor)
        #expect(model.filter.weatherType == nil)
        model.toggle(.premium)
        model.toggle(.economy)
        #expect(model.filter.segment == .economy)
    }

    @Test func runtimeLocalizationKeysExistInCatalog() throws {
        // Keys built at runtime (category.*, segment.*, weather.*) must be in Localizable.xcstrings.
        let keys = PlaceCategory.allCases.map { "category.\($0.rawValue)" }
            + BudgetSegment.allCases.map { "segment.\($0.rawValue)" }
            + WeatherType.allCases.map { "weather.\($0.rawValue)" }
        for language in ["en", "ru"] {
            let path = try #require(featuresBundle.path(forResource: language, ofType: "lproj"))
            let bundle = try #require(Bundle(path: path))
            for key in keys {
                let value = bundle.localizedString(forKey: key, value: "<missing>", table: nil)
                #expect(value != "<missing>" && value != key, "\(language): \(key)")
            }
        }
    }
}
