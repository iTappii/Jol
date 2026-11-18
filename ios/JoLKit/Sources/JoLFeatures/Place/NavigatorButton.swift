import JoLDomain
import JoLUI
import SwiftUI

/// "Open in navigator": the default navigator from Profile, others in a menu (SSOT §7).
struct NavigatorButton: View {
    @Environment(AppModel.self) private var app
    @Environment(\.openURL) private var openURL
    let place: PlaceSummary

    var body: some View {
        HStack(spacing: JoLSpacing.s) {
            Button { open(with: app.profile.navigator) } label: {
                Label {
                    Text("place.open_in \(app.profile.navigator.displayName)", bundle: .module)
                } icon: {
                    Image(systemName: "arrow.triangle.turn.up.right.diamond.fill")
                }
            }
            .buttonStyle(.jolPrimary)

            Menu {
                ForEach(NavigatorApp.allCases.filter { $0 != app.profile.navigator }) { navigator in
                    Button(navigator.displayName) { open(with: navigator) }
                }
            } label: {
                Image(systemName: "ellipsis")
                    .font(.title3.weight(.bold))
                    .foregroundStyle(JoLColor.accent)
                    .frame(width: JoLSize.primaryButton, height: JoLSize.primaryButton)
                    .background(JoLColor.accentSoft,
                                in: RoundedRectangle(cornerRadius: JoLRadius.button, style: .continuous))
            }
            .accessibilityLabel(Text("place.other_navigators", bundle: .module))
        }
    }

    private func open(with navigator: NavigatorApp) {
        let mode: NavigatorLinks.Mode = place.isDayTrip ? .driving : .walking
        let link = NavigatorLinks.link(for: navigator, to: place.coordinate, name: place.name, mode: mode)
        app.analytics.track(.navigatorOpened(navigator))
        openURL(link.app) { accepted in
            if !accepted { openURL(link.web) }
        }
    }
}
