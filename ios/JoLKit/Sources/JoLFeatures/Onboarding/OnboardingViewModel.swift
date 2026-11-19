import Foundation
import JoLDomain
import JoLNetwork
import Observation

/// Six onboarding questions (SSOT §3). Steps 1–2 are required; 3–6 can be skipped, which builds the
/// "Top Almaty" route when nothing was answered in them.
@MainActor
@Observable
final class OnboardingViewModel {
    static let stepCount = 6
    static let firstSkippableStep = 2

    var draft: TripDraft
    private(set) var step = 0
    private(set) var isGenerating = false
    var errorText: String?

    private(set) var places: [PlaceSummary] = []
    private(set) var dishes: [Dish] = []
    var placeQuery = ""

    init(currency: Currency) {
        draft = TripDraft(currency: currency)
    }

    var canContinue: Bool { draft.isStepAnswered(step) }
    var isLastStep: Bool { step == Self.stepCount - 1 }
    var canSkip: Bool { step >= Self.firstSkippableStep }
    var progress: Double { Double(step + 1) / Double(Self.stepCount) }

    var searchResults: [PlaceSummary] {
        let wanted = draft.placeIDs
        let base = places.filter { !$0.category.isFood && !wanted.contains($0.id) }
        let query = placeQuery.trimmingCharacters(in: .whitespaces)
        guard !query.isEmpty else { return Array(popular.prefix(8)) }
        return Array(base.filter { $0.name.localizedCaseInsensitiveContains(query) }.prefix(20))
    }

    /// Suggestions from the SSOT (Medeu, Charyn, Kok-Tobe) first, then the best rated.
    var popular: [PlaceSummary] {
        let wanted = draft.placeIDs
        let base = places.filter { !$0.category.isFood && !wanted.contains($0.id) }
        let slugs = ["medeu", "charyn", "kok-tobe"]
        let first = slugs.compactMap { slug in base.first { $0.slug.contains(slug) } }
        let rest = base.filter { p in !first.contains { $0.id == p.id } }
            .sorted { ($0.rating ?? 0) > ($1.rating ?? 0) }
        return first + rest
    }

    var selectedPlaces: [PlaceSummary] {
        draft.placeIDs.compactMap { id in places.first { $0.id == id } }
    }

    func loadCatalog(app: AppModel) async {
        let language = app.profile.language
        if places.isEmpty, let loaded = try? await app.repository.places(language: language) {
            places = loaded.value
        }
        if dishes.isEmpty, let loaded = try? await app.api.dishes(language: language) {
            dishes = loaded
        }
    }

    func trackStep(_ app: AppModel) {
        app.analytics.track(.onboardingStep(step + 1))
    }

    func next(app: AppModel) async -> Bool {
        guard canContinue else { return false }
        if isLastStep { return await generate(app: app) }
        step += 1
        trackStep(app)
        return false
    }

    func back() {
        if step > 0 { step -= 1 }
    }

    /// Steps 3–6 skipped: unanswered → Top Almaty, otherwise the answers so far are kept.
    func skipRemaining(app: AppModel) async -> Bool {
        app.analytics.track(.onboardingSkipped(atStep: step + 1))
        draft.topRoute = !hasOptionalAnswers
        return await generate(app: app)
    }

    private var hasOptionalAnswers: Bool {
        draft.lodgingMode != .ignore || !draft.placeIDs.isEmpty || !draft.dishIDs.isEmpty
            || !draft.styles.isEmpty
    }

    /// True when the route was built and the flow can close.
    func generate(app: AppModel) async -> Bool {
        isGenerating = true
        errorText = nil
        defer { isGenerating = false }
        do {
            try await app.generateTrip(draft)
            return true
        } catch {
            errorText = error.localizedDescription
            return false
        }
    }

    func toggle(place id: Int) {
        if let i = draft.placeIDs.firstIndex(of: id) { draft.placeIDs.remove(at: i) } else { draft.placeIDs.append(id) }
    }

    func toggle(dish id: Int) {
        if let i = draft.dishIDs.firstIndex(of: id) { draft.dishIDs.remove(at: i) } else { draft.dishIDs.append(id) }
    }

    func toggle(style: TripStyle) {
        if draft.styles.contains(style) { draft.styles.remove(style) } else { draft.styles.insert(style) }
    }
}
