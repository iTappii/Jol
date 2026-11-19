import JoLUI
import SwiftUI

public enum AppTab: String, Hashable, CaseIterable {
    case today, trip, explore, wallet, profile
}

/// TabBar: Today · Trip · Explore · Wallet · Profile (SSOT §10).
public struct RootView: View {
    @Environment(AppModel.self) private var app
    @Environment(\.scenePhase) private var scenePhase
    @State private var tab: AppTab = .explore

    public init() {}

    public var body: some View {
        TabView(selection: $tab) {
            TodayView()
                .tabItem { Label { Text("tab.today", bundle: .module) } icon: { Image(systemName: "sun.max") } }
                .tag(AppTab.today)
            TripView()
                .tabItem { Label { Text("tab.trip", bundle: .module) } icon: { Image(systemName: "calendar") } }
                .tag(AppTab.trip)
            ExploreView()
                .tabItem { Label { Text("tab.explore", bundle: .module) } icon: { Image(systemName: "map") } }
                .tag(AppTab.explore)
            WalletView()
                .tabItem { Label { Text("tab.wallet", bundle: .module) } icon: { Image(systemName: "wallet.pass") } }
                .tag(AppTab.wallet)
            ProfileView()
                .tabItem { Label { Text("tab.profile", bundle: .module) } icon: { Image(systemName: "person.crop.circle") } }
                .tag(AppTab.profile)
        }
        .tint(JoLColor.accent)
        .environment(\.locale, app.profile.language.locale)
        .task { await app.loadConfig() }
        .task { await app.restore() }
        .task { app.startSync() }
        // a tapped push asks for the Trip tab
        .onChange(of: app.requestedTab) { _, requested in
            if let requested {
                tab = requested
                app.requestedTab = nil
            }
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active {
                Task {
                    await app.refreshProposals()
                    await app.refreshNotificationStatus()
                }
            }
        }
        .sheet(item: Bindable(app).presentedProposal) { proposal in
            ProposalSheet(proposal: proposal)
                .environment(app)
                .environment(\.locale, app.profile.language.locale)
                .presentationDetents([.medium, .large])
                .presentationCornerRadius(JoLRadius.sheet)
        }
        .sheet(isPresented: Bindable(app).showNotificationPrimer) {
            NotificationPrimerSheet()
                .environment(app)
                .environment(\.locale, app.profile.language.locale)
                .presentationDetents([.medium])
                .presentationCornerRadius(JoLRadius.sheet)
        }
    }
}

struct WalletView: View {
    var body: some View {
        NavigationStack {
            EmptyStateView(
                systemImage: "wallet.pass",
                title: "wallet.empty.title",
                message: "wallet.empty.message",
                bundle: .module
            )
            .jolScreenBackground()
            .navigationTitle(Text("tab.wallet", bundle: .module))
        }
    }
}
