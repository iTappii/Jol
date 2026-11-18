import CoreText
import SwiftUI

/// Lora 700 for headings, Manrope 400–800 for text (JoL_design_v1).
///
/// Font files are not committed; `ios/scripts/fetch-fonts.sh` downloads them (SIL OFL) into
/// `JoLUI/Resources/Fonts`. Without them the app falls back to the system serif / default font,
/// so the build never breaks.
public enum JoLFont {
    nonisolated(unsafe) private static var postScriptNames: [String: String] = [:]
    private static let lock = NSLock()

    /// Call once at launch.
    public static func registerBundledFonts() {
        lock.lock(); defer { lock.unlock() }
        guard postScriptNames.isEmpty else { return }
        let urls = (Bundle.module.urls(forResourcesWithExtension: "ttf", subdirectory: nil) ?? [])
            + (Bundle.module.urls(forResourcesWithExtension: "ttf", subdirectory: "Fonts") ?? [])
        for url in urls {
            CTFontManagerRegisterFontsForURL(url as CFURL, .process, nil)
            guard let descriptors = CTFontManagerCreateFontDescriptorsFromURL(url as CFURL)
                    as? [CTFontDescriptor] else { continue }
            for d in descriptors {
                guard
                    let family = CTFontDescriptorCopyAttribute(d, kCTFontFamilyNameAttribute) as? String,
                    let name = CTFontDescriptorCopyAttribute(d, kCTFontNameAttribute) as? String
                else { continue }
                postScriptNames[family] = postScriptNames[family] ?? name
            }
        }
    }

    private static func name(for family: String) -> String? {
        lock.lock(); defer { lock.unlock() }
        return postScriptNames[family]
    }

    /// Lora (serif) heading.
    public static func title(_ size: CGFloat, relativeTo style: Font.TextStyle = .title) -> Font {
        if let name = name(for: "Lora") {
            return .custom(name, size: size, relativeTo: style).weight(.bold)
        }
        return .system(size: size, weight: .bold, design: .serif)
    }

    /// Manrope body text.
    public static func text(
        _ size: CGFloat, weight: Font.Weight = .regular, relativeTo style: Font.TextStyle = .body
    ) -> Font {
        if let name = name(for: "Manrope") {
            return .custom(name, size: size, relativeTo: style).weight(weight)
        }
        return .system(size: size, weight: weight)
    }

    public static var largeTitle: Font { title(30, relativeTo: .largeTitle) }
    public static var screenTitle: Font { title(24, relativeTo: .title) }
    public static var sectionTitle: Font { title(19, relativeTo: .title3) }
    public static var body: Font { text(16) }
    public static var bodyStrong: Font { text(16, weight: .semibold) }
    public static var caption: Font { text(13, weight: .medium, relativeTo: .caption) }
    public static var button: Font { text(17, weight: .bold, relativeTo: .headline) }
}
