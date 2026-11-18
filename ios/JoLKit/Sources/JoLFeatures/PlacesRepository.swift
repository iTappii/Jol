import Foundation
import JoLDomain
import JoLNetwork
import JoLStorage

/// Network first, SwiftData cache as fallback: the map, pins and opened cards work offline.
@MainActor
public final class PlacesRepository {
    public struct Loaded<T: Sendable>: Sendable {
        public let value: T
        public let fromCache: Bool
        public let updatedAt: Date
    }

    private let api: JoLAPIClient
    private let cache: CacheStore

    public init(api: JoLAPIClient, cache: CacheStore) {
        self.api = api
        self.cache = cache
    }

    public func config() async throws -> Loaded<AppConfig> {
        try await load(key: "config") { try await api.appConfig() }
    }

    /// The whole published list (~150–500 places); filters are applied on the device so they
    /// behave the same online and offline.
    public func places(language: AppLanguage) async throws -> Loaded<[PlaceSummary]> {
        try await load(key: "places.\(language.rawValue)") {
            try await api.places(filter: PlaceFilter(), language: language)
        }
    }

    public func place(id: Int, language: AppLanguage) async throws -> Loaded<PlaceDetail> {
        try await load(key: "place.\(id).\(language.rawValue)") {
            try await api.place(id: id, language: language)
        }
    }

    private func load<T: Codable & Sendable>(
        key: String, fetch: () async throws -> T
    ) async throws -> Loaded<T> {
        do {
            let value = try await fetch()
            cache.save(value, key: key)
            return Loaded(value: value, fromCache: false, updatedAt: .now)
        } catch APIError.notFound {
            throw APIError.notFound
        } catch {
            if let cached = cache.load(T.self, key: key) {
                return Loaded(value: cached.value, fromCache: true, updatedAt: cached.updatedAt)
            }
            throw error
        }
    }
}
