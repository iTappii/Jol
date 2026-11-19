import JoLDomain
import JoLUI
import SwiftUI

/// "В воскресенье дождь — поменять дни" (SSOT §5): what the weather suggests, and one tap to accept.
/// The plan does not change until the tourist agrees; "keep as it is" leaves it alone.
struct ProposalSheet: View {
    @Environment(AppModel.self) private var app
    @Environment(\.dismiss) private var dismiss
    let proposal: PlanProposal

    @State private var chosen: PlaceSummary?
    @State private var busy = false
    @State private var errorText: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: JoLSpacing.m) {
                Image(systemName: proposal.kind.symbol)
                    .font(.system(size: 30))
                    .foregroundStyle(JoLColor.accent)
                    .frame(width: 64, height: 64)
                    .background(JoLColor.accentSoft, in: Circle())
                    .accessibilityHidden(true)
                Text(verbatim: proposal.title)
                    .font(JoLFont.screenTitle)
                    .foregroundStyle(JoLColor.text)
                    .fixedSize(horizontal: false, vertical: true)
                Text(verbatim: proposal.body)
                    .font(JoLFont.body)
                    .foregroundStyle(JoLColor.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                content
                if let errorText {
                    Text(verbatim: errorText).font(JoLFont.caption).foregroundStyle(JoLColor.accent)
                }
                Button { Task { await accept() } } label: {
                    if busy { ProgressView().tint(.white) } else { Text(acceptTitle, bundle: .module) }
                }
                .buttonStyle(.jolPrimary)
                .disabled(busy || (proposal.kind == .indoorAlternative && chosen == nil))
                Button { Task { await app.decline(proposal); dismiss() } } label: {
                    Text("proposal.decline", bundle: .module)
                }
                .buttonStyle(.jolSecondary)
                .disabled(busy)
            }
            .padding(JoLSpacing.edge)
        }
        .jolScreenBackground()
        .onAppear {
            chosen = proposal.alternatives.first
            app.analytics.track(.screen("weather_proposal"))
        }
    }

    private var acceptTitle: LocalizedStringKey {
        switch proposal.kind {
        case .swapDays: "proposal.accept.swap"
        case .indoorAlternative: "proposal.accept.indoor"
        case .removeExcursion: "proposal.accept.remove"
        }
    }

    @ViewBuilder
    private var content: some View {
        switch proposal.kind {
        case .swapDays:
            if let day = proposal.day, let other = proposal.otherDay {
                SwapDays(day: day, other: other)
            }
        case .indoorAlternative:
            VStack(alignment: .leading, spacing: JoLSpacing.s) {
                Text("proposal.alternatives", bundle: .module).font(JoLFont.sectionTitle)
                ForEach(proposal.alternatives) { place in
                    AlternativeRow(place: place, selected: chosen?.id == place.id) { chosen = place }
                }
            }
        case .removeExcursion:
            if let place = proposal.place {
                Label { Text(verbatim: place.name).font(JoLFont.bodyStrong) } icon: {
                    Image(systemName: "mountain.2.fill")
                }
                .foregroundStyle(JoLColor.text)
                .jolCard()
            }
        }
    }

    private func accept() async {
        busy = true
        errorText = nil
        defer { busy = false }
        do {
            try await app.accept(proposal, alternative: proposal.kind == .indoorAlternative ? chosen : nil)
            dismiss()
        } catch EditFailure.rejected(let message) {
            errorText = message
        } catch EditFailure.conflict {
            errorText = String(localized: "edit.error.conflict", bundle: .module)
        } catch {
            errorText = String(localized: "edit.error.offline", bundle: .module)
        }
    }
}

extension ProposalKind {
    var symbol: String {
        switch self {
        case .swapDays: "arrow.left.arrow.right"
        case .indoorAlternative: "cloud.rain.fill"
        case .removeExcursion: "cloud.bolt.rain.fill"
        }
    }
}

// MARK: - Pieces

/// The two days side by side, each with the weather it has: why swapping helps.
private struct SwapDays: View {
    @Environment(AppModel.self) private var app
    let day: ProposalDay
    let other: ProposalDay

    var body: some View {
        VStack(spacing: JoLSpacing.s) {
            HStack(spacing: JoLSpacing.s) {
                DayChip(day: day)
                Image(systemName: "arrow.left.arrow.right")
                    .foregroundStyle(JoLColor.accent)
                    .accessibilityHidden(true)
                DayChip(day: other)
            }
        }
    }
}

private struct DayChip: View {
    @Environment(AppModel.self) private var app
    let day: ProposalDay

    var body: some View {
        VStack(spacing: 6) {
            Text("trip.day.number \(day.index + 1)", bundle: .module).font(JoLFont.bodyStrong)
            if let text = Self.dateText(day.date, locale: app.profile.language.locale) {
                Text(verbatim: text).font(JoLFont.caption).foregroundStyle(JoLColor.textSecondary)
            }
            HStack(spacing: 4) {
                WeatherIcon(condition: day.condition).font(.system(size: 20))
                Text(.dynamic("condition.\(day.condition)"), bundle: .module).font(JoLFont.caption)
            }
        }
        .frame(maxWidth: .infinity)
        .jolCard()
    }

    static func dateText(_ iso: String?, locale: Locale) -> String? {
        guard let iso, let date = TripDraft.isoDay.date(from: iso) else { return nil }
        return date.formatted(Date.FormatStyle().weekday(.abbreviated).day().month(.abbreviated)
            .locale(locale))
    }
}

private struct AlternativeRow: View {
    let place: PlaceSummary
    let selected: Bool
    let onSelect: () -> Void

    var body: some View {
        Button(action: onSelect) {
            HStack(spacing: JoLSpacing.s) {
                Image(systemName: selected ? "largecircle.fill.circle" : "circle")
                    .foregroundStyle(selected ? JoLColor.accent : JoLColor.textSecondary)
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: place.name).font(JoLFont.bodyStrong).foregroundStyle(JoLColor.text)
                    Text(.dynamic("category.\(place.category.rawValue)"), bundle: .module)
                        .font(JoLFont.caption)
                        .foregroundStyle(JoLColor.textSecondary)
                }
                Spacer()
            }
            .frame(minHeight: JoLSize.minTap)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .jolCard()
        .accessibilityAddTraits(selected ? .isSelected : [])
    }
}
