import SwiftUI
import UIKit

/// Design tokens from JoL_design_v1 ("тёплый путеводитель").
public enum JoLColor {
    public static let background = Color(hex: 0xFBF4E8)
    public static let text = Color(hex: 0x2B2118)
    public static let textSecondary = Color(hex: 0x6B5A4A)

    public static let accent = Color(hex: 0xA4431F)        // terracotta: primary buttons, active tab
    public static let accentSoft = Color(hex: 0xF6DDD0)
    public static let olive = Color(hex: 0x3E5B3A)
    public static let oliveSoft = Color(hex: 0xDCE6D3)
    public static let sand = Color(hex: 0xEBDDC3)
    public static let line = Color(hex: 0xE6D8BF)
    public static let ochre = Color(hex: 0xD9A441)         // sun, stars, "moderate"
    public static let card = Color.white.opacity(0.72)

    /// Crowd levels (phase 5). Always shown with the word "estimate".
    public enum Crowd {
        public static let quiet = Color(hex: 0x5C8A57)
        public static let moderate = Color(hex: 0xD9A441)
        public static let busy = Color(hex: 0xA4431F)
        public static let veryBusy = Color(hex: 0x5E1F0B)
    }
}

public enum JoLRadius {
    public static let card: CGFloat = 20
    public static let cardLarge: CGFloat = 22
    public static let button: CGFloat = 18
    public static let chip: CGFloat = 22
    public static let sheet: CGFloat = 28
}

public enum JoLSpacing {
    public static let xs: CGFloat = 4
    public static let s: CGFloat = 8
    public static let m: CGFloat = 16
    public static let l: CGFloat = 24
    public static let xl: CGFloat = 32
    /// Screen edge inset (20–24 pt).
    public static let edge: CGFloat = 20
}

public enum JoLSize {
    public static let minTap: CGFloat = 44
    public static let primaryButton: CGFloat = 54
}

public extension Color {
    init(hex: UInt32, opacity: Double = 1) {
        self.init(
            .sRGB,
            red: Double((hex >> 16) & 0xFF) / 255,
            green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255,
            opacity: opacity
        )
    }
}

public extension UIColor {
    convenience init(hex: UInt32) {
        self.init(
            red: CGFloat((hex >> 16) & 0xFF) / 255,
            green: CGFloat((hex >> 8) & 0xFF) / 255,
            blue: CGFloat(hex & 0xFF) / 255,
            alpha: 1
        )
    }
}
