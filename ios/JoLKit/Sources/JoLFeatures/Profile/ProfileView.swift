import JoLDomain
import JoLMap
import JoLUI
import SwiftUI

/// Local profile without an account (phase 1): language, currency, default navigator,
/// offline map status. Sign-in, notifications and account deletion arrive in phase 2.
struct ProfileView: View {
    @Environment(AppModel.self) private var app
    @State private var showLogin = false
    @State private var confirmDelete = false
    @State private var deleteFailed = false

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

                accountSection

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
            .sheet(isPresented: $showLogin) {
                LoginSheet { showLogin = false }
                    .environment(app)
                    .environment(\.locale, app.profile.language.locale)
            }
            .confirmationDialog(Text("profile.delete.title", bundle: .module), isPresented: $confirmDelete,
                                titleVisibility: .visible) {
                Button(role: .destructive) { Task { await deleteAccount() } } label: {
                    Text("profile.delete.confirm", bundle: .module)
                }
            } message: {
                Text("profile.delete.message", bundle: .module)
            }
            .alert(Text("profile.delete.failed", bundle: .module), isPresented: $deleteFailed) {
                Button {} label: { Text("common.close", bundle: .module) }
            }
            .onChange(of: app.profile.language) { _, _ in app.startOfflineDownload() }
        }
    }

    /// Sign-in state; deleting the account is an App Store requirement.
    @ViewBuilder
    private var accountSection: some View {
        Section {
            if let account = app.account {
                LabeledContent {
                    Text(verbatim: account.email ?? "Apple ID")
                } label: {
                    Label { Text("profile.account", bundle: .module) } icon: { Image(systemName: "person.crop.circle") }
                }
                NotificationsRow()
                Button { Task { await app.signOut() } } label: { Text("profile.sign_out", bundle: .module) }
                Button(role: .destructive) { confirmDelete = true } label: {
                    Text("profile.delete.button", bundle: .module)
                }
            } else {
                Button { showLogin = true } label: {
                    Label { Text("profile.sign_in", bundle: .module) } icon: { Image(systemName: "person.crop.circle.badge.plus") }
                }
            }
        } footer: {
            Text(LocalizedStringKey(app.account == nil ? "profile.account.footer.anonymous"
                                                       : "profile.account.footer.signed_in"), bundle: .module)
        }
    }

    private func deleteAccount() async {
        do { try await app.deleteAccount() } catch { deleteFailed = true }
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
