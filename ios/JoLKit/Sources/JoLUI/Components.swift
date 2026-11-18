import SwiftUI

// MARK: - Buttons

/// One main action per screen: terracotta, 54 pt high, radius 18.
public struct PrimaryButtonStyle: ButtonStyle {
    public init() {}
    public func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(JoLFont.button)
            .foregroundStyle(.white)
            .frame(maxWidth: .infinity, minHeight: JoLSize.primaryButton)
            .background(JoLColor.accent.opacity(configuration.isPressed ? 0.85 : 1),
                        in: RoundedRectangle(cornerRadius: JoLRadius.button, style: .continuous))
            .contentShape(Rectangle())
    }
}

public struct SecondaryButtonStyle: ButtonStyle {
    public init() {}
    public func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(JoLFont.button)
            .foregroundStyle(JoLColor.accent)
            .frame(maxWidth: .infinity, minHeight: JoLSize.minTap + 4)
            .background(JoLColor.accentSoft.opacity(configuration.isPressed ? 0.7 : 1),
                        in: RoundedRectangle(cornerRadius: JoLRadius.button, style: .continuous))
            .contentShape(Rectangle())
    }
}

public extension ButtonStyle where Self == PrimaryButtonStyle {
    static var jolPrimary: PrimaryButtonStyle { .init() }
}

public extension ButtonStyle where Self == SecondaryButtonStyle {
    static var jolSecondary: SecondaryButtonStyle { .init() }
}

// MARK: - Chip

/// Pill-shaped toggle chip used for filters and onboarding answers.
public struct Chip: View {
    let title: LocalizedStringKey
    let bundle: Bundle?
    let systemImage: String?
    let isOn: Bool
    let action: () -> Void

    public init(_ title: LocalizedStringKey, bundle: Bundle? = nil, systemImage: String? = nil,
                isOn: Bool, action: @escaping () -> Void) {
        self.title = title
        self.bundle = bundle
        self.systemImage = systemImage
        self.isOn = isOn
        self.action = action
    }

    public var body: some View {
        Button(action: action) {
            HStack(spacing: 6) {
                if let systemImage { Image(systemName: systemImage).imageScale(.small) }
                Text(title, bundle: bundle)
            }
            .font(JoLFont.text(15, weight: .semibold))
            .padding(.horizontal, 14)
            .frame(minHeight: 36)
            .foregroundStyle(isOn ? Color.white : JoLColor.text)
            .background(isOn ? JoLColor.olive : Color.white,
                        in: Capsule(style: .continuous))
            .overlay(Capsule(style: .continuous).stroke(isOn ? .clear : JoLColor.line))
            .frame(minHeight: JoLSize.minTap)
            .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isOn ? .isSelected : [])
    }
}

// MARK: - Badge

public struct Badge: View {
    let text: Text
    let foreground: Color
    let background: Color

    public init(_ text: Text, foreground: Color = JoLColor.olive, background: Color = JoLColor.oliveSoft) {
        self.text = text
        self.foreground = foreground
        self.background = background
    }

    public init(verbatim: String, foreground: Color = JoLColor.olive, background: Color = JoLColor.oliveSoft) {
        self.init(Text(verbatim), foreground: foreground, background: background)
    }

    public var body: some View {
        text
            .font(JoLFont.text(13, weight: .bold, relativeTo: .caption))
            .padding(.horizontal, 10)
            .padding(.vertical, 4)
            .foregroundStyle(foreground)
            .background(background, in: Capsule())
    }
}

// MARK: - Card

public struct CardModifier: ViewModifier {
    public func body(content: Content) -> some View {
        content
            .padding(JoLSpacing.m)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(JoLColor.card, in: RoundedRectangle(cornerRadius: JoLRadius.card, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: JoLRadius.card, style: .continuous).stroke(JoLColor.line))
    }
}

public extension View {
    func jolCard() -> some View { modifier(CardModifier()) }

    /// Cream screen background that also colours the navigation area.
    func jolScreenBackground() -> some View {
        background(JoLColor.background.ignoresSafeArea())
            .scrollContentBackground(.hidden)
    }
}

// MARK: - Empty state

public struct EmptyStateView: View {
    let systemImage: String
    let title: LocalizedStringKey
    let message: LocalizedStringKey
    let bundle: Bundle?

    public init(systemImage: String, title: LocalizedStringKey, message: LocalizedStringKey,
                bundle: Bundle? = nil) {
        self.systemImage = systemImage
        self.title = title
        self.message = message
        self.bundle = bundle
    }

    public var body: some View {
        VStack(spacing: JoLSpacing.m) {
            Image(systemName: systemImage)
                .font(.system(size: 44, weight: .regular))
                .foregroundStyle(JoLColor.accent)
                .frame(width: 88, height: 88)
                .background(JoLColor.accentSoft, in: Circle())
            Text(title, bundle: bundle)
                .font(JoLFont.screenTitle)
                .foregroundStyle(JoLColor.text)
                .multilineTextAlignment(.center)
            Text(message, bundle: bundle)
                .font(JoLFont.body)
                .foregroundStyle(JoLColor.textSecondary)
                .multilineTextAlignment(.center)
        }
        .padding(JoLSpacing.l)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}
