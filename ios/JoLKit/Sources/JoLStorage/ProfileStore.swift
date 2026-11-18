import Foundation
import JoLDomain
import Observation

/// Local profile without an account (phase 1): language, currency, default navigator.
/// Synced to the server `User` after sign-in in phase 2.
@MainActor
@Observable
public final class ProfileStore {
    private enum Key {
        static let language = "profile.language"
        static let currency = "profile.currency"
        static let navigator = "profile.navigator"
    }

    private let defaults: UserDefaults

    public var language: AppLanguage {
        didSet { defaults.set(language.rawValue, forKey: Key.language) }
    }

    public var currency: Currency {
        didSet { defaults.set(currency.rawValue, forKey: Key.currency) }
    }

    public var navigator: NavigatorApp {
        didSet { defaults.set(navigator.rawValue, forKey: Key.navigator) }
    }

    public init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        language = defaults.string(forKey: Key.language).flatMap(AppLanguage.init(rawValue:))
            ?? AppLanguage.fromPreferred()
        currency = defaults.string(forKey: Key.currency).flatMap(Currency.init(rawValue:))
            ?? Locale.current.currency.flatMap { Currency(rawValue: $0.identifier) }
            ?? .USD
        navigator = defaults.string(forKey: Key.navigator).flatMap(NavigatorApp.init(rawValue:)) ?? .apple
    }
}
