import JoLUI
import SwiftUI

public enum AppTab: String, Hashable, CaseIterable {
    case today, trip, explore, wallet, profile
}

/// TabBar: Today · Trip · Explore · Wallet · Profile (SSOT §10).
public struct RootView: View {
    @Environment(AppModel.self) private var app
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
    }
}

struct TodayView: View {
    var body: some View {
        NavigationStack {
            EmptyStateView(
                systemImage: "sun.max",
                title: "today.empty.title",
                message: "today.empty.message",
                bundle: .module
            )
            .jolScreenBackground()
            .navigationTitle(Text("tab.today", bundle: .module))
        }
    }
}

struct TripView: View {
    var body: some View {
        NavigationStack {
            EmptyStateView(
                systemImage: "calendar",
                title: "trip.empty.title",
                message: "trip.empty.message",
                bundle: .module
            )
            .jolScreenBackground()
            .navigationTitle(Text("tab.trip", bundle: .module))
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
