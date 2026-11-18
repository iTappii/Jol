import Foundation
import JoLDomain
import JoLMap
import JoLNetwork
import JoLStorage
import Observation

/// Composition root shared by all screens through the SwiftUI environment.
@MainActor
@Observable
public final class AppModel {
    public let api: JoLAPIClient
    public let profile: ProfileStore
    public let analytics: any Analytics
    public let repository: PlacesRepository
    public let offlineMap: OfflineMapManager

    /// Loaded once per launch (or from cache when offline); drives the map.
    public private(set) var config: AppConfig?

    public init(api: JoLAPIClient, profile: ProfileStore, analytics: any Analytics,
                cache: CacheStore, offlineMap: OfflineMapManager) {
        self.api = api
        self.profile = profile
        self.analytics = analytics
        self.repository = PlacesRepository(api: api, cache: cache)
        self.offlineMap = offlineMap
    }

    /// Builds the live graph from Info.plist (`JOLAPIBaseURL`, set per configuration in xcconfig).
    public static func live(bundle: Bundle = .main) -> AppModel {
        let raw = bundle.object(forInfoDictionaryKey: "JOLAPIBaseURL") as? String ?? ""
        let url = URL(string: raw) ?? URL(string: "http://localhost:8000")!
        return AppModel(
            api: JoLAPIClient(baseURL: url),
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
}
