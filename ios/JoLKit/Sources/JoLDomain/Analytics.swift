import Foundation
import os

/// Product analytics behind a protocol: the provider (PostHog or TelemetryDeck) is an open
/// question in SSOT §11. Swap `ConsoleAnalytics` for a real client once it is decided.
public protocol Analytics: Sendable {
    func track(_ event: AnalyticsEvent)
}

public struct AnalyticsEvent: Sendable, Equatable {
    public let name: String
    public let properties: [String: String]

    public init(_ name: String, _ properties: [String: String] = [:]) {
        self.name = name
        self.properties = properties
    }
}

public extension AnalyticsEvent {
    static func screen(_ name: String) -> AnalyticsEvent { .init("screen_view", ["screen": name]) }
    static func placeOpened(id: Int) -> AnalyticsEvent { .init("place_opened", ["place_id": "\(id)"]) }
    static func navigatorOpened(_ app: NavigatorApp) -> AnalyticsEvent {
        .init("navigator_opened", ["app": app.rawValue])
    }
}

public struct ConsoleAnalytics: Analytics {
    private static let log = Logger(subsystem: "kz.jol", category: "analytics")
    public init() {}
    public func track(_ event: AnalyticsEvent) {
        Self.log.debug("\(event.name, privacy: .public) \(event.properties.description, privacy: .public)")
    }
}

/// Onboarding funnel (SSOT §11): step views → route shown → route saved.
public extension AnalyticsEvent {
    static func onboardingStep(_ step: Int) -> AnalyticsEvent {
        .init("onboarding_step", ["step": "\(step)"])
    }

    static func onboardingSkipped(atStep step: Int) -> AnalyticsEvent {
        .init("onboarding_skipped", ["step": "\(step)"])
    }

    static func routeRequested(days: Int, topRoute: Bool) -> AnalyticsEvent {
        .init("route_requested", ["days": "\(days)", "top_route": "\(topRoute)"])
    }

    static func routeShown(days: Int, topRoute: Bool, unplaced: Int) -> AnalyticsEvent {
        .init("route_shown", ["days": "\(days)", "top_route": "\(topRoute)", "unplaced": "\(unplaced)"])
    }

    static func routeSaved(method: String) -> AnalyticsEvent {
        .init("route_saved", ["method": method])
    }
}
