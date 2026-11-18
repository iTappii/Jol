import JoLDomain
import JoLUI
import SwiftUI

/// "Trip overview" (SSOT §10): day cards (date, weather, theme, spend), budget summary,
/// the "didn't fit" list and the Save button that opens the sign-in sheet.
struct TripOverviewView: View {
    @Environment(AppModel.self) private var app
    let trip: Trip
    let onNewTrip: () -> Void

    @State private var showLogin = false
    @State private var isSaving = false
    @State private var saveFailed = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: JoLSpacing.m) {
                if trip.isTopRoute {
                    Label { Text("trip.top_route", bundle: .module) } icon: { Image(systemName: "star.fill") }
                        .font(JoLFont.caption)
                        .foregroundStyle(JoLColor.ochre)
                }
                BudgetSummaryCard(trip: trip)
                ForEach(trip.warnings.filter { $0.day == nil }) { WarningBanner(text: $0.message) }
                ForEach(trip.days) { day in
                    NavigationLink {
                        TripDayView(day: day, warnings: trip.warnings.filter { $0.day == day.index })
                    } label: {
                        DayCard(day: day)
                    }
                    .buttonStyle(.plain)
                }
                if !trip.unplaced.isEmpty { UnplacedSection(wishes: trip.unplaced) }
            }
            .padding(.horizontal, JoLSpacing.edge)
            .padding(.vertical, JoLSpacing.m)
        }
        .safeAreaInset(edge: .bottom) { saveBar }
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button(action: onNewTrip) { Image(systemName: "plus") }
                    .accessibilityLabel(Text("trip.new", bundle: .module))
            }
        }
        .sheet(isPresented: $showLogin) {
            LoginSheet { showLogin = false }
                .environment(app)
                .environment(\.locale, app.profile.language.locale)
                .presentationDetents([.large])
                .presentationCornerRadius(JoLRadius.sheet)
        }
        .alert(Text("trip.save.failed", bundle: .module), isPresented: $saveFailed) {
            Button { Task { await save() } } label: { Text("common.retry", bundle: .module) }
            Button(role: .cancel) {} label: { Text("common.cancel", bundle: .module) }
        }
        .onAppear { app.analytics.track(.screen("trip_overview")) }
    }

    @ViewBuilder
    private var saveBar: some View {
        Group {
            if trip.saved {
                Label { Text("trip.saved", bundle: .module) } icon: { Image(systemName: "checkmark.circle.fill") }
                    .font(JoLFont.bodyStrong)
                    .foregroundStyle(JoLColor.olive)
                    .frame(maxWidth: .infinity, minHeight: JoLSize.primaryButton)
            } else {
                Button { Task { await save() } } label: {
                    if isSaving { ProgressView().tint(.white) } else { Text("trip.save", bundle: .module) }
                }
                .buttonStyle(.jolPrimary)
                .disabled(isSaving)
            }
        }
        .padding(.horizontal, JoLSpacing.edge)
        .padding(.vertical, JoLSpacing.s)
        .background(JoLColor.background)
    }

    /// Sign-in is asked for only here, after the route was shown.
    private func save() async {
        isSaving = true
        defer { isSaving = false }
        do {
            let saved = try await app.saveCurrentTrip()
            if !saved { showLogin = true }
        } catch {
            saveFailed = true
        }
    }
}

// MARK: - Cards

private struct BudgetSummaryCard: View {
    @Environment(AppModel.self) private var app
    let trip: Trip

    var body: some View {
        let budget = trip.budget
        let price = app.priceFormatter
        VStack(alignment: .leading, spacing: JoLSpacing.s) {
            Text("trip.budget.title", bundle: .module).font(JoLFont.sectionTitle)
            HStack(alignment: .firstTextBaseline) {
                Text(verbatim: price.format(kzt: budget.plannedTotalKZT)).font(JoLFont.text(26, weight: .heavy))
                if let total = budget.budgetTotalKZT {
                    Text("trip.budget.of \(price.format(kzt: total))", bundle: .module)
                        .font(JoLFont.caption)
                        .foregroundStyle(JoLColor.textSecondary)
                }
            }
            HStack(spacing: JoLSpacing.s) {
                Badge(Text(.dynamic("segment.\(budget.segment.rawValue)"), bundle: .module))
                if let over = budget.overBudgetPercent, over > 0 {
                    Badge(Text("trip.budget.over \(over)", bundle: .module),
                          foreground: JoLColor.accent, background: JoLColor.accentSoft)
                }
            }
            if budget.plannedLodgingKZT > 0 {
                Text("trip.budget.lodging \(price.format(kzt: budget.plannedLodgingKZT))", bundle: .module)
                    .font(JoLFont.caption)
                    .foregroundStyle(JoLColor.textSecondary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(JoLSpacing.m)
        .jolCard()
    }
}

private struct WarningBanner: View {
    let text: String

    var body: some View {
        Label { Text(text).font(JoLFont.caption) } icon: { Image(systemName: "exclamationmark.triangle.fill") }
            .foregroundStyle(JoLColor.accent)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(JoLSpacing.m)
            .background(JoLColor.accentSoft, in: RoundedRectangle(cornerRadius: JoLRadius.card, style: .continuous))
    }
}

struct WeatherIcon: View {
    let condition: String

    var body: some View {
        Image(systemName: symbol).symbolRenderingMode(.multicolor)
    }

    private var symbol: String {
        let c = condition.lowercased()
        if c.contains("snow") { return "cloud.snow" }
        if c.contains("storm") || c.contains("thunder") { return "cloud.bolt.rain" }
        if c.contains("rain") || c.contains("shower") || c.contains("drizzle") { return "cloud.rain" }
        if c.contains("fog") { return "cloud.fog" }
        if c.contains("wind") { return "wind" }
        if c.contains("clear") || c.contains("sun") { return "sun.max" }
        return "cloud.sun"
    }
}

private struct DayCard: View {
    @Environment(AppModel.self) private var app
    let day: TripDay

    var body: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.s) {
            HStack {
                title
                Spacer()
                WeatherIcon(condition: day.weather.condition).font(.system(size: 22))
                if let hi = day.weather.tempMax {
                    Text(verbatim: "\(Int(hi.rounded()))°").font(JoLFont.bodyStrong)
                }
            }
            Text(verbatim: day.themeLabel).font(JoLFont.body).foregroundStyle(JoLColor.textSecondary)
            HStack(spacing: JoLSpacing.s) {
                Badge(Text("trip.day.places \(day.sights.count)", bundle: .module))
                if day.isExcursion {
                    Badge(Text("trip.day.excursion", bundle: .module),
                          foreground: JoLColor.accent, background: JoLColor.accentSoft)
                }
                if !day.weather.isForecast {
                    Badge(Text("trip.day.typical", bundle: .module),
                          foreground: JoLColor.textSecondary, background: JoLColor.sand)
                }
                Spacer()
                Text(verbatim: app.priceFormatter.format(kzt: day.totalKZT)).font(JoLFont.bodyStrong)
            }
        }
        .foregroundStyle(JoLColor.text)
        .padding(JoLSpacing.m)
        .jolCard()
    }

    @ViewBuilder
    private var title: some View {
        if let date = day.parsedDate {
            Text(date, format: .dateTime.weekday(.wide).day().month(.abbreviated)).font(JoLFont.sectionTitle)
        } else {
            Text("trip.day.number \(day.index + 1)", bundle: .module).font(JoLFont.sectionTitle)
        }
    }
}

/// Wishes that did not fit: shown with the reason, never silently dropped.
private struct UnplacedSection: View {
    let wishes: [TripWish]

    var body: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.s) {
            Text("trip.unplaced.title", bundle: .module).font(JoLFont.sectionTitle)
            ForEach(wishes) { wish in
                HStack(alignment: .top, spacing: JoLSpacing.s) {
                    Image(systemName: wish.kind == .dish ? "fork.knife" : "mappin.circle")
                        .foregroundStyle(JoLColor.accent)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(verbatim: wish.title).font(JoLFont.bodyStrong)
                        if let reason = wish.reasonText {
                            Text(verbatim: reason).font(JoLFont.caption).foregroundStyle(JoLColor.textSecondary)
                        }
                    }
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(JoLSpacing.m)
        .jolCard()
    }
}

// MARK: - Day

/// A day's timeline: time, place, why it is here today, and the transfer to the next stop.
/// Editing, the map and "how to get there" arrive in phase 3.
struct TripDayView: View {
    let day: TripDay
    let warnings: [TripWarning]

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: JoLSpacing.m) {
                Text(verbatim: day.themeLabel).font(JoLFont.body).foregroundStyle(JoLColor.textSecondary)
                ForEach(warnings) { WarningBanner(text: $0.message) }
                ForEach(day.items) { item in
                    ItemRow(item: item)
                    if let leg = item.legToNext { LegRow(leg: leg) }
                }
            }
            .padding(JoLSpacing.edge)
        }
        .jolScreenBackground()
        .navigationTitle(title)
        .navigationBarTitleDisplayMode(.inline)
    }

    private var title: Text {
        if let date = day.parsedDate {
            return Text(date, format: .dateTime.weekday(.wide).day().month(.abbreviated))
        }
        return Text("trip.day.number \(day.index + 1)", bundle: .module)
    }
}

private struct ItemRow: View {
    @Environment(AppModel.self) private var app
    let item: TripItem

    var body: some View {
        HStack(alignment: .top, spacing: JoLSpacing.m) {
            Text(verbatim: TimeFormat.clock(item.startMinute))
                .font(JoLFont.text(15, weight: .bold))
                .monospacedDigit()
                .frame(width: 52, alignment: .leading)
            VStack(alignment: .leading, spacing: 4) {
                HStack {
                    Image(systemName: item.kind == .meal ? "fork.knife" : "mappin.circle.fill")
                        .foregroundStyle(JoLColor.accent)
                    Text(verbatim: item.place.name).font(JoLFont.bodyStrong)
                }
                Text(verbatim: item.reason).font(JoLFont.caption).foregroundStyle(JoLColor.textSecondary)
                HStack(spacing: JoLSpacing.s) {
                    Text("trip.item.until \(TimeFormat.clock(item.endMinute))", bundle: .module)
                    if item.costKZT > 0 { Text(verbatim: app.priceFormatter.format(kzt: item.costKZT)) }
                }
                .font(JoLFont.caption)
                .foregroundStyle(JoLColor.textSecondary)
            }
            Spacer(minLength: 0)
        }
        .padding(JoLSpacing.m)
        .jolCard()
    }
}

private struct LegRow: View {
    let leg: TripLeg

    var body: some View {
        HStack(spacing: JoLSpacing.s) {
            Image(systemName: symbol)
            Text("trip.leg.minutes \(leg.minutes)", bundle: .module)
            Text("trip.leg.approximate", bundle: .module)
        }
        .font(JoLFont.caption)
        .foregroundStyle(JoLColor.textSecondary)
        .padding(.leading, 68)
    }

    private var symbol: String {
        switch leg.mode {
        case .walk: "figure.walk"
        case .transit: "bus"
        case .taxi, .car: "car"
        case .transfer: "car.side"
        }
    }
}
