import Foundation

/// Prices are stored in tenge; the tourist sees them in their currency (SSOT §3 step 2).
public struct PriceFormatter: Sendable {
    public let currency: Currency
    public let kztPerUnit: [Currency: Double]
    public let locale: Locale

    public init(currency: Currency, kztPerUnit: [Currency: Double], locale: Locale) {
        self.currency = currency
        self.kztPerUnit = kztPerUnit
        self.locale = locale
    }

    /// "2 500 ₸" or "≈ $5". Falls back to tenge when the rate is unknown.
    public func format(kzt: Int) -> String {
        if kzt == 0 { return "" }
        guard currency != .KZT, let rate = kztPerUnit[currency], rate > 0 else {
            return Self.tenge(kzt, locale: locale)
        }
        let value = Double(kzt) / rate
        let rounded = value >= 20 ? (value / 5).rounded() * 5 : max(1, value.rounded())
        let number = rounded.formatted(.number.precision(.fractionLength(0)).locale(locale))
        return currency == .USD || currency == .EUR
            ? "≈ \(currency.symbol)\(number)"
            : "≈ \(number) \(currency.symbol)"
    }

    static func tenge(_ kzt: Int, locale: Locale) -> String {
        "\(kzt.formatted(.number.locale(locale))) ₸"
    }
}

public enum DistanceFormatter {
    public static func format(meters: Double, locale: Locale) -> String {
        let measurement = meters < 1000
            ? Measurement(value: (meters / 10).rounded() * 10, unit: UnitLength.meters)
            : Measurement(value: (meters / 100).rounded() / 10, unit: UnitLength.kilometers)
        return measurement.formatted(
            .measurement(width: .abbreviated, usage: .asProvided, numberFormatStyle: .number.precision(.fractionLength(0...1)))
                .locale(locale)
        )
    }
}
