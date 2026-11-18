import JoLDomain
import JoLMap
import JoLUI
import SwiftUI

/// Local profile without an account (phase 1): language, currency, default navigator,
/// offline map status. Sign-in, notifications and account deletion arrive in phase 2.
struct ProfileView: View {
    @Environment(AppModel.self) private var app

    var body: some View {
        @Bindable var profile = app.profile
        NavigationStack {
            List {
                Section {
                    Picker(selection: $profile.language) {
                        ForEach(AppLanguage.allCases) { Text(verbatim: $0.nativeName).tag($0) }
                    } label: {
                        Label { Text("profile.language", bundle: .module) } icon: { Image(systemName: "globe") }
                    }
                    Picker(selection: $profile.currency) {
                        ForEach(Currency.allCases) { Text(verbatim: "\($0.rawValue) \($0.symbol)").tag($0) }
                    } label: {
                        Label { Text("profile.currency", bundle: .module) } icon: { Image(systemName: "banknote") }
                    }
                    Picker(selection: $profile.navigator) {
                        ForEach(NavigatorApp.allCases) { Text(verbatim: $0.displayName).tag($0) }
                    } label: {
                        Label { Text("profile.navigator", bundle: .module) } icon: {
                            Image(systemName: "arrow.triangle.turn.up.right.diamond")
                        }
                    }
                } footer: {
                    Text("profile.settings.footer", bundle: .module)
                }

                Section {
                    OfflineMapRow(status: app.offlineMap.status)
                } footer: {
                    Text("profile.offline.footer", bundle: .module)
                }

                Section {
                    ServerStatusRow()
                    LabeledContent {
                        Text(Self.appVersion)
                    } label: {
                        Text("profile.version", bundle: .module)
                    }
                }
            }
            .font(JoLFont.body)
            .tint(JoLColor.accent)
            .jolScreenBackground()
            .navigationTitle(Text("tab.profile", bundle: .module))
            .onChange(of: app.profile.language) { _, _ in app.startOfflineDownload() }
        }
    }

    static var appVersion: String {
        let info = Bundle.main.infoDictionary
        let version = info?["CFBundleShortVersionString"] as? String ?? "–"
        let build = info?["CFBundleVersion"] as? String ?? "–"
        return "\(version) (\(build))"
    }
}

private struct OfflineMapRow: View {
    let status: OfflineMapManager.Status

    var body: some View {
        HStack {
            Label { Text("profile.offline_map", bundle: .module) } icon: { Image(systemName: "map") }
            Spacer()
            switch status {
            case .idle:
                Text("profile.offline.waiting", bundle: .module).foregroundStyle(JoLColor.textSecondary)
            case .downloading(let progress):
                Text(progress, format: .percent.precision(.fractionLength(0)))
                    .monospacedDigit()
                    .foregroundStyle(JoLColor.textSecondary)
            case .ready:
                Label { Text("profile.offline.ready", bundle: .module) } icon: {
                    Image(systemName: "checkmark.circle.fill")
                }
                .foregroundStyle(JoLColor.olive)
            case .failed:
                Text("profile.offline.failed", bundle: .module).foregroundStyle(JoLColor.accent)
            }
        }
    }
}
