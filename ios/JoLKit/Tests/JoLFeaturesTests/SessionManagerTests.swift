import Testing
@testable import JoLFeatures

/// Which trip a request is about decides whether it carries the claim token (anonymous trip) or the
/// account's token. Phase 3 forgot to send either for the edit calls.
@Suite struct SessionManagerTests {
    @Test func tripIDIsReadFromTheTripPath() {
        #expect(SessionManager.tripID(in: "/v1/trips/abc") == "abc")
        #expect(SessionManager.tripID(in: "/v1/trips/abc/edits") == "abc")
        #expect(SessionManager.tripID(in: "/v1/trips/abc/items/7/replacements") == "abc")
        #expect(SessionManager.tripID(in: "/v1/trips/abc/proposals/p1/accept") == "abc")
        #expect(SessionManager.tripID(in: "/v1/trips/abc?x=1") == "abc")
    }

    @Test func generatingATripIsNotATripYet() {
        #expect(SessionManager.tripID(in: "/v1/trips/generate") == nil)
        #expect(SessionManager.tripID(in: "/v1/trips") == nil)
        #expect(SessionManager.tripID(in: nil) == nil)
    }

    @Test func bestTimeNamesItsTripInTheQuery() {
        #expect(SessionManager.tripID(in: "/v1/places/5/best-time?trip_id=abc&lang=ru") == "abc")
        #expect(SessionManager.tripID(in: "/v1/places/5/best-time?lang=ru&trip_id=abc") == "abc")
        #expect(SessionManager.tripID(in: "/v1/places/5/best-time?lang=ru") == nil)
        #expect(SessionManager.tripID(in: "/v1/places/5/best-time") == nil)
        #expect(SessionManager.tripID(in: "/v1/places/5/best-time?trip_id=") == nil)
    }
}
