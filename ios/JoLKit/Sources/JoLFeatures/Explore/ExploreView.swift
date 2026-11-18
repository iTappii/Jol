import JoLUI
import SwiftUI

struct ExploreView: View {
    var body: some View {
        NavigationStack {
            EmptyStateView(systemImage: "map", title: "tab.explore", message: "explore.loading",
                           bundle: .module)
                .jolScreenBackground()
        }
    }
}
