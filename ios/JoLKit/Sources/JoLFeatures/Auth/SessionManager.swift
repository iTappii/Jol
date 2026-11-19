import Foundation
import JoLDomain
import JoLNetwork
import JoLStorage

/// Holds the account tokens (Keychain) and the claim tokens of anonymous trips, and decides which
/// `Authorization` header each request gets. Refreshes the access token a little before it expires;
/// parallel requests share one refresh because the refresh token rotates (reuse would sign us out).
public actor SessionManager: RequestAuthorizer {
    private enum Key {
        static let access = "auth.access"
        static let refresh = "auth.refresh"
        static let expires = "auth.expires"
        static let user = "auth.user"
        static func trip(_ id: String) -> String { "trip.\(id)" }
    }

    private let keychain: KeychainStore
    private let plainAPI: JoLAPIClient
    private var refreshTask: Task<Result<AuthSession, Error>, Never>?

    /// `plainAPI` must be a client without an authorizer (refresh must not recurse into this actor).
    public init(keychain: KeychainStore, plainAPI: JoLAPIClient) {
        self.keychain = keychain
        self.plainAPI = plainAPI
    }

    // MARK: Account

    public func currentUser() -> UserAccount? {
        guard keychain.get(Key.refresh) != nil,
              let raw = keychain.get(Key.user)?.data(using: .utf8) else { return nil }
        return try? JSONDecoder().decode(UserAccount.self, from: raw)
    }

    public func store(_ session: AuthSession) {
        keychain.set(session.accessToken, for: Key.access)
        keychain.set(session.refreshToken, for: Key.refresh)
        keychain.set(String(session.expiresAt.timeIntervalSince1970), for: Key.expires)
        if let data = try? JSONEncoder().encode(session.user) {
            keychain.set(String(data: data, encoding: .utf8), for: Key.user)
        }
    }

    /// Ends the session on the server (best effort) and forgets the tokens.
    public func signOut() async {
        if let refresh = keychain.get(Key.refresh) {
            try? await plainAPI.logout(refreshToken: refresh)
        }
        clearAccount()
    }

    /// After account deletion: everything stored for this app goes, claim tokens included.
    public func wipe() {
        keychain.removeAll()
    }

    private func clearAccount() {
        for key in [Key.access, Key.refresh, Key.expires, Key.user] { keychain.set(nil, for: key) }
    }

    // MARK: Anonymous trips

    public func rememberTripToken(_ token: String, for tripID: String) {
        keychain.set(token, for: Key.trip(tripID))
    }

    public func tripToken(for tripID: String) -> String? { keychain.get(Key.trip(tripID)) }

    public func forgetTripToken(for tripID: String) { keychain.set(nil, for: Key.trip(tripID)) }

    // MARK: RequestAuthorizer

    public func authorization(operationID: String, path: String?) async -> String? {
        switch operationID {
        case "getTrip", "deleteTrip", "editPlan", "getReplacements", "listProposals", "acceptProposal",
             "declineProposal", "getBestTime":
            // An unclaimed trip is read and edited with its claim token; once claimed, the account
            // owns it. (Phase 3 left the edit calls out of this list: they went out anonymous.)
            if let id = Self.tripID(in: path), let token = tripToken(for: id) { return "Trip \(token)" }
            return await bearer()
        case "generateTrip", "claimTrip", "listTrips", "getMe", "updateMe", "deleteAccount",
             "setPushToken", "clearPushToken":
            return await bearer()
        default:
            return nil
        }
    }

    /// The trip a request is about: `/v1/trips/{id}/...`, or the `trip_id` query parameter (best time).
    static func tripID(in path: String?) -> String? {
        guard let path else { return nil }
        let halves = path.split(separator: "?", maxSplits: 1).map(String.init)
        let parts = halves.first?.split(separator: "/").map(String.init) ?? []
        if let i = parts.firstIndex(of: "trips"), parts.indices.contains(i + 1) {
            let id = parts[i + 1]
            return id == "generate" ? nil : id
        }
        if halves.count == 2 {
            for pair in halves[1].split(separator: "&") {
                let kv = pair.split(separator: "=", maxSplits: 1).map(String.init)
                if kv.count == 2, kv[0] == "trip_id", !kv[1].isEmpty { return kv[1] }
            }
        }
        return nil
    }

    private func bearer() async -> String? {
        guard let access = keychain.get(Key.access) else { return nil }
        let expires = keychain.get(Key.expires).flatMap(TimeInterval.init) ?? 0
        if Date().timeIntervalSince1970 < expires - 30 { return "Bearer \(access)" }
        if let fresh = await refresh() { return "Bearer \(fresh.accessToken)" }
        return "Bearer \(access)"
    }

    private func refresh() async -> AuthSession? {
        let task: Task<Result<AuthSession, Error>, Never>
        if let running = refreshTask {
            task = running
        } else {
            guard let token = keychain.get(Key.refresh) else { return nil }
            let api = plainAPI
            task = Task {
                do { return .success(try await api.refreshSession(refreshToken: token)) } catch { return .failure(error) }
            }
            refreshTask = task
        }
        let result = await task.value
        refreshTask = nil
        switch result {
        case .success(let session):
            store(session)
            return session
        case .failure(let error):
            // A rejected refresh token means the session is over; a network error is not.
            if case APIError.unauthorized = error { clearAccount() }
            if case APIError.conflict = error { clearAccount() }
            return nil
        }
    }
}
