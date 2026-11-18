import Foundation
import JoLDomain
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

    public init(api: JoLAPIClient, profile: ProfileStore, analytics: any Analytics) {
        self.api = api
        self.profile = profile
        self.analytics = analytics
    }

    /// Builds the live graph from Info.plist (`JOLAPIBaseURL`, set per configuration in xcconfig).
    public static func live(bundle: Bundle = .main) -> AppModel {
        let raw = bundle.object(forInfoDictionaryKey: "JOLAPIBaseURL") as? String ?? ""
        let url = URL(string: raw) ?? URL(string: "http://localhost:8000")!
        return AppModel(
            api: JoLAPIClient(baseURL: url),
            profile: ProfileStore(),
            analytics: ConsoleAnalytics()
        )
    }
}
