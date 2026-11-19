import JoLDomain
import JoLUI
import SwiftUI

/// "Заменить точку": three places of the same kind nearby, each already checked against the day
/// (opening hours, time, budget). Picking one swaps it in and re-plans the day.
struct ReplaceSheet: View {
    @Environment(AppModel.self) private var app
    @Environment(\.dismiss) private var dismiss
    let item: TripItem
    let day: TripDay

    @State private var options: [PlaceReplacement]?
    @State private var failed = false
    @State private var busyID: Int?
    @State private var errorText: LocalizedStringKey?
    @State private var errorVerbatim: String?

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: JoLSpacing.m) {
                    Text("replace.subtitle \(item.place.name)", bundle: .module)
                        .font(JoLFont.body)
                        .foregroundStyle(JoLColor.textSecondary)
                    if let options {
                        if options.isEmpty {
                            Text("replace.none", bundle: .module).font(JoLFont.body)
                        }
                        ForEach(options) { option in row(option) }
                    } else if failed {
                        Text("replace.failed", bundle: .module).font(JoLFont.body)
                    } else {
                        ProgressView().frame(maxWidth: .infinity)
                    }
                    if let errorVerbatim {
                        Text(verbatim: errorVerbatim).font(JoLFont.caption).foregroundStyle(JoLColor.accent)
                    } else if let errorText {
                        Text(errorText, bundle: .module).font(JoLFont.caption).foregroundStyle(JoLColor.accent)
                    }
                }
                .padding(JoLSpacing.edge)
            }
            .jolScreenBackground()
            .navigationTitle(Text("replace.title", bundle: .module))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button { dismiss() } label: { Text("common.close", bundle: .module) }
                }
            }
            .task { await load() }
        }
    }

    private func row(_ option: PlaceReplacement) -> some View {
        Button { Task { await choose(option) } } label: {
            VStack(alignment: .leading, spacing: JoLSpacing.xs) {
                HStack {
                    Text(verbatim: option.place.name).font(JoLFont.bodyStrong)
                    Spacer()
                    if busyID == option.id { ProgressView() }
                }
                HStack(spacing: JoLSpacing.s) {
                    Text(verbatim: "\(option.distanceMeters) m")
                    if option.costKZT > 0 { Text(verbatim: app.priceFormatter.format(kzt: option.costKZT)) }
                    if option.costDeltaKZT != 0 {
                        Text(verbatim: (option.costDeltaKZT > 0 ? "+" : "−")
                             + app.priceFormatter.format(kzt: abs(option.costDeltaKZT)))
                            .foregroundStyle(option.costDeltaKZT > 0 ? JoLColor.accent : JoLColor.olive)
                    }
                    if option.place.isOpenNow == true { Text("replace.open_now", bundle: .module) }
                }
                .font(JoLFont.caption)
                .foregroundStyle(JoLColor.textSecondary)
            }
            .foregroundStyle(JoLColor.text)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(JoLSpacing.m)
            .jolCard()
        }
        .buttonStyle(.plain)
        .disabled(busyID != nil)
    }

    private func load() async {
        guard let tripID = app.trip?.id else { return }
        do {
            options = try await app.api.replacements(tripID: tripID, itemID: item.id)
        } catch {
            failed = true
        }
    }

    private func choose(_ option: PlaceReplacement) async {
        busyID = option.id
        errorText = nil
        errorVerbatim = nil
        defer { busyID = nil }
        do {
            try await app.apply(.replace(item: item.id, day: day.id, with: option.place.id))
            dismiss()
        } catch EditFailure.offline {
            errorText = "edit.error.offline"
        } catch EditFailure.conflict {
            errorText = "edit.error.conflict"
        } catch EditFailure.rejected(let message) {
            errorVerbatim = message
        } catch {
            errorText = "edit.error.generic"
        }
    }
}
