import JoLUI
import SwiftUI

struct ProfileView: View {
    var body: some View {
        NavigationStack {
            List {
                Section { ServerStatusRow() }
            }
            .jolScreenBackground()
            .navigationTitle(Text("tab.profile", bundle: .module))
        }
    }
}
