import JoLDomain
import JoLUI
import SwiftUI

/// Calls `GET /health` through the generated client (phase 0 acceptance check).
struct ServerStatusRow: View {
    @Environment(AppModel.self) private var app
    @State private var state: LoadState = .loading

    enum LoadState: Equatable {
        case loading
        case ok(ServerStatus)
        case failed(String)
    }

    var body: some View {
        HStack {
            Text("profile.server", bundle: .module)
            Spacer()
            switch state {
            case .loading:
                ProgressView()
            case .ok(let status):
                Label { Text(verbatim: "\(status.version) · \(status.environment)") } icon: {
                    Image(systemName: "checkmark.circle.fill")
                }
                    .foregroundStyle(JoLColor.olive)
                    .labelStyle(.titleAndIcon)
            case .failed:
                Label { Text("profile.server.offline", bundle: .module) } icon: {
                    Image(systemName: "wifi.slash")
                }
                .foregroundStyle(JoLColor.textSecondary)
            }
        }
        .font(JoLFont.text(15, weight: .medium))
        .task { await load() }
        .accessibilityElement(children: .combine)
    }

    private func load() async {
        do {
            state = .ok(try await app.api.health())
        } catch {
            state = .failed(error.localizedDescription)
        }
    }
}
