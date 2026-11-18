import JoLDomain
import JoLUI
import SwiftUI

/// Trip tab: the saved/current trip, or the entry to onboarding.
struct TripView: View {
    @Environment(AppModel.self) private var app
    @State private var showOnboarding = false

    var body: some View {
        NavigationStack {
            Group {
                if let trip = app.trip {
                    TripOverviewView(trip: trip) { showOnboarding = true }
                } else if app.isRestoringTrip {
                    ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    VStack(spacing: 0) {
                        EmptyStateView(systemImage: "calendar", title: "trip.empty.title",
                                       message: "trip.empty.message", bundle: .module)
                        Button { showOnboarding = true } label: { Text("trip.plan", bundle: .module) }
                            .buttonStyle(.jolPrimary)
                            .padding(.horizontal, JoLSpacing.edge)
                            .padding(.bottom, JoLSpacing.l)
                    }
                }
            }
            .jolScreenBackground()
            .navigationTitle(Text("tab.trip", bundle: .module))
        }
        .fullScreenCover(isPresented: $showOnboarding) {
            OnboardingView(currency: app.profile.currency)
                .environment(app)
                .environment(\.locale, app.profile.language.locale)
        }
    }
}
