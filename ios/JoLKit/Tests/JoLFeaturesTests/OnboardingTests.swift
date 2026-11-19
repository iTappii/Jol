import Foundation
import Testing
@testable import JoLDomain
@testable import JoLFeatures

@MainActor
@Suite struct OnboardingTests {
    @Test func firstTwoStepsAreRequired() {
        let model = OnboardingViewModel(currency: .USD)
        #expect(model.canContinue)               // step 1: days default to 3
        model.draft.days = 0
        #expect(!model.canContinue)
        model.draft.days = 5
        #expect(!model.canSkip)
    }

    @Test func budgetAcceptsAmountOrSegment() {
        var draft = TripDraft(currency: .EUR)
        #expect(!draft.isStepAnswered(1))
        draft.budgetAmount = 500
        #expect(draft.isStepAnswered(1))
        draft.budgetAmount = nil
        draft.segment = .economy
        #expect(draft.isStepAnswered(1))
    }

    @Test func optionalStepsCanBeSkippedFromTheThirdStep() {
        #expect(OnboardingViewModel.firstSkippableStep == 2)
        #expect(OnboardingViewModel.stepCount == 6)
        #expect(TripDraft().isStepAnswered(3) && TripDraft().isStepAnswered(5))
    }

    @Test func togglesPlacesDishesAndStyles() {
        let model = OnboardingViewModel(currency: .KZT)
        model.toggle(place: 7)
        model.toggle(place: 9)
        model.toggle(place: 7)
        #expect(model.draft.placeIDs == [9])
        model.toggle(dish: 1)
        #expect(model.draft.dishIDs == [1])
        model.toggle(style: .quiet)
        #expect(model.draft.styles == [.quiet])
        model.toggle(style: .quiet)
        #expect(model.draft.styles.isEmpty)
    }

    @Test func tripRuntimeLocalizationKeysExistInCatalog() throws {
        let keys = TripStyle.allCases.map { "style.\($0.rawValue)" }
            + TripPace.allCases.map { "pace.\($0.rawValue)" }
            + TripTransport.allCases.map { "transport.\($0.rawValue)" }
            + LodgingMode.allCases.map { "lodging.\($0.rawValue)" }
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

@Suite struct SessionPathTests {
    @Test func extractsTripIDFromRequestPath() {
        #expect(SessionManager.tripID(in: "/v1/trips/abc-123") == "abc-123")
        #expect(SessionManager.tripID(in: "/v1/trips/abc-123/claim?x=1") == "abc-123")
        #expect(SessionManager.tripID(in: "/v1/trips/generate") == nil)
        #expect(SessionManager.tripID(in: "/v1/trips") == nil)
        #expect(SessionManager.tripID(in: nil) == nil)
    }
}
