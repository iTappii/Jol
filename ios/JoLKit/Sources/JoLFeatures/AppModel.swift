import Foundation
import JoLDomain
import JoLMap
import JoLNetwork
import JoLStorage
import Observation
import OSLog

/// Composition root shared by all screens through the SwiftUI environment.
@MainActor
@Observable
public final class AppModel {
    public let api: JoLAPIClient
    public let profile: ProfileStore
    public let analytics: any Analytics
    public let repository: PlacesRepository
    public let offlineMap: OfflineMapManager
    public let sessions: SessionManager

    /// Signed-in account (nil = anonymous). Sign-in is only ever asked for when saving a trip.
    public private(set) var account: UserAccount?
    /// The trip shown in the Trip tab; restored from the server on launch.
    public private(set) var trip: Trip?
    public private(set) var isRestoringTrip = false
    /// Set by the app target once the Google SDK is configured (open item).
    public var googleProvider: (any GoogleIDTokenProvider)?

    private static let log = Logger(subsystem: "kz.jol", category: "trip")
    private static let lastTripKey = "trip.last"
    private let defaults: UserDefaults

    /// Loaded once per launch (or from cache when offline); drives the map.
    public private(set) var config: AppConfig?

    public init(api: JoLAPIClient, sessions: SessionManager, profile: ProfileStore, analytics: any Analytics,
                cache: CacheStore, offlineMap: OfflineMapManager, defaults: UserDefaults = .standard) {
        self.api = api
        self.sessions = sessions
        self.defaults = defaults
        self.profile = profile
        self.analytics = analytics
        self.repository = PlacesRepository(api: api, cache: cache)
        self.offlineMap = offlineMap
    }

    /// Builds the live graph from Info.plist (`JOLAPIBaseURL`, set per configuration in xcconfig).
    public static func live(bundle: Bundle = .main) -> AppModel {
        let raw = bundle.object(forInfoDictionaryKey: "JOLAPIBaseURL") as? String ?? ""
        let url = URL(string: raw) ?? URL(string: "http://localhost:8000")!
        let sessions = SessionManager(keychain: KeychainStore(), plainAPI: JoLAPIClient(baseURL: url))
        return AppModel(
            api: JoLAPIClient(baseURL: url, authorizer: sessions),
            sessions: sessions,
            profile: ProfileStore(),
            analytics: ConsoleAnalytics(),
            cache: CacheStore.makeDefault(),
            offlineMap: OfflineMapManager()
        )
    }

    /// Fetches config and starts (or resumes) the offline map download for the current language.
    public func loadConfig() async {
        if let loaded = try? await repository.config() {
            config = loaded.value
        }
        startOfflineDownload()
    }

    public func startOfflineDownload() {
        guard let config else { return }
        offlineMap.ensureDownloaded(regions: config.offlineRegions,
                                    styleURL: config.styleURL(for: profile.language))
    }

    public var priceFormatter: PriceFormatter {
        PriceFormatter(currency: profile.currency, kztPerUnit: config?.kztPerUnit ?? [:],
                       locale: profile.language.locale)
    }

    // MARK: - Trip

    /// Restores the account and the last trip when the app starts.
    public func restore() async {
        account = await sessions.currentUser()
        guard trip == nil, let id = defaults.string(forKey: Self.lastTripKey) else { return }
        isRestoringTrip = true
        defer { isRestoringTrip = false }
        do {
            trip = try await api.trip(id: id)
        } catch APIError.notFound {
            defaults.removeObject(forKey: Self.lastTripKey)
        } catch {
            Self.log.error("could not restore trip: \(error.localizedDescription, privacy: .public)")
        }
    }

    /// Builds the route (≈ a minute for a week). Anonymous trips keep their claim token in the Keychain.
    @discardableResult
    public func generateTrip(_ draft: TripDraft) async throws -> Trip {
        analytics.track(.routeRequested(days: draft.days, topRoute: draft.topRoute))
        let generated = try await api.generateTrip(draft, language: profile.language)
        if let token = generated.claimToken {
            await sessions.rememberTripToken(token, for: generated.id)
        }
        defaults.set(generated.id, forKey: Self.lastTripKey)
        trip = generated
        if generated.saved { analytics.track(.routeSaved(method: "signed_in")) }
        analytics.track(.routeShown(days: generated.daysCount, topRoute: generated.isTopRoute,
                                    unplaced: generated.unplaced.count))
        return generated
    }

    /// Called by the login sheet; attaches the shown (anonymous) trip to the new account.
    public func completeSignIn(_ session: AuthSession, method: String) async throws {
        await sessions.store(session)
        account = session.user
        try await claimCurrentTrip(method: method)
    }

    /// "Save": needs an account. Returns false when the user still has to sign in.
    @discardableResult
    public func saveCurrentTrip() async throws -> Bool {
        guard trip != nil else { return true }
        guard account != nil else { return false }
        try await claimCurrentTrip(method: "account")
        return true
    }

    private func claimCurrentTrip(method: String) async throws {
        guard let current = trip, !current.saved else { return }
        guard let token = await sessions.tripToken(for: current.id) else {
            // Generated while signed in: already ours.
            trip = try await api.trip(id: current.id)
            return
        }
        trip = try await api.claimTrip(id: current.id, token: token)
        await sessions.forgetTripToken(for: current.id)
        analytics.track(.routeSaved(method: method))
    }

    public func signOut() async {
        await sessions.signOut()
        account = nil
    }

    /// Deletes the account on the server, then everything stored on the device.
    public func deleteAccount() async throws {
        try await api.deleteAccount()
        await sessions.wipe()
        defaults.removeObject(forKey: Self.lastTripKey)
        account = nil
        trip = nil
    }

    public func discardTrip() {
        trip = nil
        defaults.removeObject(forKey: Self.lastTripKey)
    }
}
