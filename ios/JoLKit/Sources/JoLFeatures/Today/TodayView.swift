import JoLDomain
import JoLUI
import SwiftUI

/// "План на сегодня" (SSOT §10): today's map and timeline. Works without a connection from the
/// cached plan; visited / skipped marks are queued and sent when the network is back.
struct TodayView: View {
    @Environment(AppModel.self) private var app

    var body: some View {
        NavigationStack {
            if let day = app.todayDay {
                DayPlanView(dayID: day.id)
                    // "It rains now": looked at again every few minutes while the screen is open
                    .task {
                        while !Task.isCancelled {
                            try? await Task.sleep(for: .seconds(300))
                            await app.refreshProposals()
                        }
                    }
            } else {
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
}
