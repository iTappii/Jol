import Foundation
import JoLDomain
import Observation

@MainActor
@Observable
final class ExploreViewModel {
    enum State: Equatable {
        case loading
        case loaded
        case failed
    }

    private(set) var state: State = .loading
    private(set) var allPlaces: [PlaceSummary] = []
    private(set) var isFromCache = false
    private(set) var loadedLanguage: AppLanguage?
    private var loadedAt: Date?

    var filter = PlaceFilter()
    var selectedID: Int?

    var visiblePlaces: [PlaceSummary] { allPlaces.filter(filter.matches) }
    var selectedPlace: PlaceSummary? { allPlaces.first { $0.id == selectedID } }

    /// Reloads when the language changed or the list is older than 10 minutes ("open now").
    func load(repository: PlacesRepository, language: AppLanguage, force: Bool = false) async {
        let fresh = loadedAt.map { Date.now.timeIntervalSince($0) < 600 } ?? false
        if !force, fresh, loadedLanguage == language, !isFromCache { return }
        if allPlaces.isEmpty { state = .loading }
        do {
            let loaded = try await repository.places(language: language)
            allPlaces = loaded.value
            isFromCache = loaded.fromCache
            loadedAt = loaded.updatedAt
            loadedLanguage = language
            state = .loaded
            if let selectedID, !allPlaces.contains(where: { $0.id == selectedID }) {
                self.selectedID = nil
            }
        } catch {
            state = allPlaces.isEmpty ? .failed : .loaded
        }
    }

    func toggle(_ weather: WeatherType) {
        filter.weatherType = filter.weatherType == weather ? nil : weather
    }

    func toggle(_ segment: BudgetSegment) {
        filter.segment = filter.segment == segment ? nil : segment
    }
}
