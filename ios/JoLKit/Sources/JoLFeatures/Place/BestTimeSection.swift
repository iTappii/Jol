import JoLDomain
import JoLUI
import SwiftUI

/// "Лучшее время для визита", the weather part (SSOT §5): the best day and the best hours of it,
/// with mountain safety warnings. Inside a trip the days are the trip's; otherwise the next week.
/// Crowds join in phase 5.
struct BestTimeSection: View {
    @Environment(AppModel.self) private var app
    let placeID: Int

    @State private var best: BestTime?

    private struct LoadKey: Equatable {
        let language: AppLanguage
        let tripID: String?
    }

    var body: some View {
        Group {
            if let best, let day = best.bestDay {
                VStack(alignment: .leading, spacing: JoLSpacing.s) {
                    Text("best_time.title", bundle: .module).font(JoLFont.sectionTitle)
                    VStack(alignment: .leading, spacing: 12) {
                        row("calendar", "best_time.day") { dayText(day) }
                        if let hours = best.hours {
                            row("clock", "best_time.hours") {
                                Text(verbatim: hours.label).monospacedDigit()
                                if hours.isEstimate {
                                    Text("best_time.estimate", bundle: .module)
                                        .font(JoLFont.caption)
                                        .foregroundStyle(JoLColor.textSecondary)
                                }
                            }
                        }
                    }
                    .jolCard()
                    ForEach(day.warnings) { warning in
                        Label {
                            Text(verbatim: warning.text)
                                .font(JoLFont.text(15, weight: .medium))
                                .fixedSize(horizontal: false, vertical: true)
                        } icon: {
                            Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(JoLColor.accent)
                        }
                        .foregroundStyle(JoLColor.text)
                        .padding(JoLSpacing.m)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(JoLColor.accentSoft, in: RoundedRectangle(cornerRadius: JoLRadius.card,
                                                                              style: .continuous))
                    }
                    Text("best_time.footer", bundle: .module)
                        .font(JoLFont.caption)
                        .foregroundStyle(JoLColor.textSecondary)
                }
            }
        }
        .task(id: LoadKey(language: app.profile.language, tripID: app.trip?.id)) { await load() }
    }

    private func row<Content: View>(_ symbol: String, _ title: LocalizedStringKey,
                                    @ViewBuilder content: () -> Content) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            Image(systemName: symbol).foregroundStyle(JoLColor.olive).frame(width: 22)
            VStack(alignment: .leading, spacing: 2) {
                Text(title, bundle: .module).font(JoLFont.caption).foregroundStyle(JoLColor.textSecondary)
                HStack(spacing: 6) { content() }
            }
        }
        .font(JoLFont.text(16, weight: .medium))
        .foregroundStyle(JoLColor.text)
    }

    @ViewBuilder
    private func dayText(_ day: BestDay) -> some View {
        WeatherIcon(condition: day.condition)
        Text(verbatim: Self.dateText(day.date, locale: app.profile.language.locale))
        if let index = day.dayIndex {
            Text("best_time.trip_day \(index + 1)", bundle: .module)
                .font(JoLFont.caption)
                .foregroundStyle(JoLColor.textSecondary)
        }
    }

    static func dateText(_ iso: String, locale: Locale) -> String {
        guard let date = TripDraft.isoDay.date(from: iso) else { return iso }
        return date.formatted(Date.FormatStyle().weekday(.wide).day().month(.wide).locale(locale))
    }

    private func load() async {
        do {
            let loaded = try await app.api.bestTime(placeID: placeID, tripID: app.trip?.id,
                                                    language: app.profile.language)
            best = loaded
            if loaded.hasContent {
                let warned = !(loaded.bestDay?.warnings.isEmpty ?? true)
                app.analytics.track(.bestTimeShown(hasWarnings: warned))
            }
        } catch {
            best = nil  // the card works without it
        }
    }
}
