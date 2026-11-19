import Foundation
import JoLDomain
import JoLMap
import JoLNetwork
import JoLStorage
import Network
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
    private let cache: CacheStore

    /// Signed-in account (nil = anonymous). Sign-in is only ever asked for when saving a trip.
    public private(set) var account: UserAccount?
    /// The trip shown in the Trip tab; restored from the server on launch.
    public private(set) var trip: Trip?
    public private(set) var isRestoringTrip = false
    /// Edits made without a connection, waiting to reach the server (phase 3).
    public private(set) var pending = PendingEdits()
    public private(set) var isOnline = true
    /// Set when a queued edit could not be applied; shown once, then cleared by the screen.
    public var syncNotice: SyncNotice?
    private var isFlushing = false
    private var monitor: NWPathMonitor?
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
        self.cache = cache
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
        // Edits made offline last time come first: the server does not know them yet.
        if let queued = cache.load(PendingEdits.self, key: Self.pendingKey(id))?.value, !queued.isEmpty,
           let cached = cache.load(Trip.self, key: Self.tripKey(id))?.value {
            pending = queued
            trip = cached
            await flushEdits()
            return
        }
        do {
            adopt(try await api.trip(id: id))
        } catch APIError.notFound {
            defaults.removeObject(forKey: Self.lastTripKey)
        } catch {
            Self.log.error("could not restore trip: \(error.localizedDescription, privacy: .public)")
            // No connection: the plan, place cards and the map still open from the cache.
            if let cached = cache.load(Trip.self, key: Self.tripKey(id))?.value {
                trip = cached
                isOnline = false
            }
        }
    }

    // MARK: - Plan today and edits (phase 3)

    private static func tripKey(_ id: String) -> String { "trip.plan.\(id)" }
    private static func pendingKey(_ id: String) -> String { "trip.pending.\(id)" }

    /// Shows `new` as the current trip and keeps a copy for offline use.
    private func adopt(_ new: Trip?) {
        trip = new
        persist()
    }

    private func persist() {
        guard let trip else { return }
        cache.save(trip.withoutClaimToken(), key: Self.tripKey(trip.id))
        cache.save(pending, key: Self.pendingKey(trip.id))
    }

    /// The day the "Today" tab shows: today's date, else the first day that still has open points.
    public var todayDay: TripDay? {
        guard let trip else { return nil }
        let today = TripDraft.isoDay.string(from: Date())
        if let day = trip.days.first(where: { $0.date == today }) { return day }
        if trip.days.contains(where: { $0.date != nil }) { return nil }
        return trip.days.first { $0.items.contains { $0.status == .planned } } ?? trip.days.first
    }

    /// Watches the connection; when it comes back, queued edits are sent.
    public func startSync() {
        guard monitor == nil else { return }
        let monitor = NWPathMonitor()
        monitor.pathUpdateHandler = { [weak self] path in
            let online = path.status == .satisfied
            Task { @MainActor in
                guard let self else { return }
                self.isOnline = online
                if online { await self.flushEdits() }
            }
        }
        monitor.start(queue: DispatchQueue(label: "kz.jol.network"))
        self.monitor = monitor
    }

    /// Applies one edit. Marks and removals work offline (applied here, queued); everything that
    /// needs routing or re-planning needs the server and throws `EditFailure.offline` without it.
    public func apply(_ op: PlanEditOp) async throws {
        guard let current = trip else { return }
        analytics.track(.planEdited(op.kind))
        if op.kind == .setStatus, op.status == .visited,
           let item = current.days.flatMap(\.items).first(where: { $0.id == op.itemID }) {
            analytics.track(.pointVisited(placeID: item.place.id, offline: !isOnline))
        }
        if op.worksOffline {
            pending.append(op, on: current)
            trip = current.applyingLocally(op)
            persist()
            await flushEdits()
            return
        }
        await flushEdits()
        guard pending.isEmpty, let latest = trip else { throw EditFailure.offline }
        let outcome: EditOutcome
        do {
            outcome = try await api.edit(
                tripID: latest.id, clientID: UUID().uuidString, ops: [op],
                baseVersions: Dictionary(op.touchedDays.compactMap { id in
                    latest.days.first { $0.id == id }.map { (id, $0.version) }
                }, uniquingKeysWith: { first, _ in first }))
        } catch let error as APIError {
            throw error
        } catch {
            throw EditFailure.offline
        }
        switch outcome {
        case .applied(let updated):
            adopt(updated)
        case .versionConflict:
            await refreshTrip()
            throw EditFailure.conflict
        case .rejected(_, let message):
            throw EditFailure.rejected(message)
        }
    }

    /// Sends the queued edits as one batch; on any failure to reach the server they stay queued.
    public func flushEdits() async {
        guard !isFlushing, let current = trip, !pending.isEmpty else { return }
        isFlushing = true
        defer { isFlushing = false }
        let batch = pending
        do {
            let outcome = try await api.edit(tripID: current.id, clientID: batch.clientID, ops: batch.ops,
                                             baseVersions: batch.baseVersions)
            switch outcome {
            case .applied(let updated):
                pending.acknowledge(batch.ops.count, on: updated)
                var shown = updated
                for op in pending.ops { shown = shown.applyingLocally(op) }
                trip = shown
                analytics.track(.editsSynced(count: batch.ops.count))
            case .versionConflict:
                pending = PendingEdits()
                await refreshTrip()
                syncNotice = .conflict
            case .rejected(_, let message):
                pending = PendingEdits()
                await refreshTrip()
                syncNotice = .rejected(message)
            }
            persist()
        } catch APIError.notFound {
            pending = PendingEdits()
        } catch {
            Self.log.info("edits stay queued: \(error.localizedDescription, privacy: .public)")
        }
    }

    private func refreshTrip() async {
        guard let id = trip?.id, let fresh = try? await api.trip(id: id) else { return }
        adopt(fresh)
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
        adopt(generated)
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
            adopt(try await api.trip(id: current.id))
            return
        }
        adopt(try await api.claimTrip(id: current.id, token: token))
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
        forgetCachedTrip()
    }

    public func discardTrip() {
        forgetCachedTrip()
        defaults.removeObject(forKey: Self.lastTripKey)
    }

    private func forgetCachedTrip() {
        if let id = trip?.id {
            cache.remove(key: Self.tripKey(id))
            cache.remove(key: Self.pendingKey(id))
        }
        pending = PendingEdits()
        trip = nil
    }
}

/// Why an edit did not go through; the screen shows a message for each.
public enum EditFailure: Error, Equatable {
    /// Needs the server (routing, re-planning) and there is no connection.
    case offline
    /// The plan was changed elsewhere; it has been reloaded, try again.
    case conflict
    /// Not allowed or does not fit; the text is in the trip language.
    case rejected(String)
}

/// What happened to edits that were waiting for the network.
public enum SyncNotice: Equatable, Sendable {
    case conflict
    case rejected(String)
}
