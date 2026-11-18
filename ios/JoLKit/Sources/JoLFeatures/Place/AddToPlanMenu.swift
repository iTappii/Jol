import JoLDomain
import JoLUI
import SwiftUI

/// "Add to plan": the tourist's own point goes into the chosen day, which is then re-planned.
struct AddToPlanMenu: View {
    @Environment(AppModel.self) private var app
    let place: PlaceSummary
    let trip: Trip

    @State private var state: AddState = .idle
    private enum AddState: Equatable { case idle, busy, added, failed(String) }

    var body: some View {
        VStack(spacing: JoLSpacing.xs) {
            Menu {
                ForEach(trip.days) { day in
                    Button { Task { await add(to: day) } } label: { Text(title(day)) }
                }
            } label: {
                Label { Text("place.add_to_plan", bundle: .module) } icon: { Image(systemName: "plus.circle") }
                    .font(JoLFont.bodyStrong)
                    .foregroundStyle(JoLColor.accent)
                    .frame(maxWidth: .infinity, minHeight: JoLSize.minTap)
            }
            .disabled(state == .busy)
            switch state {
            case .added:
                Text("place.added", bundle: .module).font(JoLFont.caption).foregroundStyle(JoLColor.olive)
            case .failed(let message):
                Text(verbatim: message).font(JoLFont.caption).foregroundStyle(JoLColor.accent)
            default:
                EmptyView()
            }
        }
    }

    private func title(_ day: TripDay) -> String {
        if let date = day.parsedDate {
            return date.formatted(.dateTime.weekday(.wide).day().month(.abbreviated))
        }
        return String(localized: "trip.day.number \(day.index + 1)", bundle: .module)
    }

    private func add(to day: TripDay) async {
        state = .busy
        do {
            try await app.apply(.add(place: place.id, day: day.id))
            state = .added
        } catch EditFailure.rejected(let message) {
            state = .failed(message)
        } catch EditFailure.conflict {
            state = .failed(String(localized: "edit.error.conflict", bundle: .module))
        } catch {
            state = .failed(String(localized: "edit.error.offline", bundle: .module))
        }
    }
}
