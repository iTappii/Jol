import SwiftUI

extension LocalizedStringKey {
    /// A key built at runtime, e.g. `.dynamic("category.\(category.rawValue)")`.
    /// `LocalizedStringKey("a.\(x)")` would instead create the format key "a.%@".
    static func dynamic(_ key: String) -> LocalizedStringKey { LocalizedStringKey(key) }
}

/// The bundle holding Localizable.xcstrings (exposed for tests).
let featuresBundle = Bundle.module
