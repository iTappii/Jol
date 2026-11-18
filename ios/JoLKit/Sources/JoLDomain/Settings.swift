import Foundation

/// Interface and content language (SSOT §3: EN, RU in MVP).
public enum AppLanguage: String, CaseIterable, Codable, Sendable, Identifiable {
    case en, ru
    public var id: String { rawValue }
    public var locale: Locale { Locale(identifier: rawValue) }
    public var nativeName: String {
        switch self {
        case .en: "English"
        case .ru: "Русский"
        }
    }

    /// Best match for the device language; Russian for ru/kk/uk/be speakers, otherwise English.
    public static func fromPreferred(_ identifiers: [String] = Locale.preferredLanguages) -> AppLanguage {
        guard let first = identifiers.first?.lowercased() else { return .en }
        return ["ru", "kk", "uk", "be"].contains(where: { first.hasPrefix($0) }) ? .ru : .en
    }
}

public enum Currency: String, CaseIterable, Codable, Sendable, Identifiable {
    case KZT, USD, EUR, RUB
    public var id: String { rawValue }
    public var symbol: String {
        switch self {
        case .KZT: "₸"
        case .USD: "$"
        case .EUR: "€"
        case .RUB: "₽"
        }
    }
}

/// External navigator for "Open in navigator" (SSOT §7).
public enum NavigatorApp: String, CaseIterable, Codable, Sendable, Identifiable {
    case apple, dgis, google
    public var id: String { rawValue }
    public var displayName: String {
        switch self {
        case .apple: "Apple Maps"
        case .dgis: "2GIS"
        case .google: "Google Maps"
        }
    }
}

/// Server liveness answer used by phase 0 to prove the generated client works.
public struct ServerStatus: Sendable, Equatable {
    public let status: String
    public let version: String
    public let environment: String
    public var isOK: Bool { status == "ok" }

    public init(status: String, version: String, environment: String) {
        self.status = status
        self.version = version
        self.environment = environment
    }
}
