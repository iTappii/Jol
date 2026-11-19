import JoLDomain
import JoLUI
import SwiftUI

/// Place card (SSOT §10). Phase 1 shows photos, description, segment and price, hours, dishes
/// and "Open in navigator". Crowd, best time and points blocks are added in phases 4, 5, 7.
struct PlaceDetailView: View {
    @Environment(AppModel.self) private var app
    @Environment(\.dismiss) private var dismiss
    let summary: PlaceSummary

    @State private var detail: PlaceDetail?
    @State private var fromCache = false
    @State private var failed = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: JoLSpacing.l) {
                    PhotoCarousel(urls: detail?.photoURLs ?? summary.photoURL.map { [$0] } ?? [],
                                  category: summary.category)
                    header
                    if fromCache { OfflineNote() }
                    facts
                    if let text = detail?.description, !text.isEmpty {
                        Text(text)
                            .font(JoLFont.body)
                            .foregroundStyle(JoLColor.text)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if let detail, !detail.weeklyHours.isEmpty {
                        HoursSection(detail: detail, locale: app.profile.language.locale)
                    }
                    if summary.weatherType != .indoor { BestTimeSection(placeID: summary.id) }
                    if let dishes = detail?.dishes, !dishes.isEmpty {
                        DishesSection(dishes: dishes)
                    }
                    if let detail { InfoSection(detail: detail) }
                    if detail == nil && !failed {
                        ProgressView().frame(maxWidth: .infinity)
                    }
                    if failed {
                        Text("place.error", bundle: .module)
                            .font(JoLFont.body)
                            .foregroundStyle(JoLColor.textSecondary)
                    }
                }
                .padding(.horizontal, JoLSpacing.edge)
                .padding(.bottom, 120)
            }
            .jolScreenBackground()
            .safeAreaInset(edge: .bottom) {
                VStack(spacing: JoLSpacing.xs) {
                    if let trip = app.trip { AddToPlanMenu(place: summary, trip: trip) }
                    NavigatorButton(place: summary)
                }
                    .padding(.horizontal, JoLSpacing.edge)
                    .padding(.vertical, JoLSpacing.s)
                    .background(JoLColor.background.opacity(0.96))
            }
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button { dismiss() } label: {
                        Image(systemName: "xmark.circle.fill")
                            .symbolRenderingMode(.hierarchical)
                            .font(.title2)
                            .foregroundStyle(JoLColor.textSecondary)
                    }
                    .accessibilityLabel(Text("common.close", bundle: .module))
                }
            }
            .task(id: app.profile.language) { await load() }
            .onAppear { app.analytics.track(.placeOpened(id: summary.id)) }
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.s) {
            Label {
                Text(.dynamic("category.\(summary.category.rawValue)"), bundle: .module)
            } icon: {
                Image(systemName: summary.category.symbol)
            }
            .font(JoLFont.text(14, weight: .semibold))
            .foregroundStyle(JoLColor.accent)
            Text(detail?.summary.name ?? summary.name)
                .font(JoLFont.largeTitle)
                .foregroundStyle(JoLColor.text)
                .fixedSize(horizontal: false, vertical: true)
            FlowBadges(summary: detail?.summary ?? summary)
        }
    }

    @ViewBuilder
    private var facts: some View {
        let place = detail?.summary ?? summary
        let formatter = app.priceFormatter
        VStack(alignment: .leading, spacing: 12) {
            if let status = place.isOpenNow {
                FactRow(systemImage: "clock") {
                    OpenStatusText(isOpen: status, until: detail?.openStatusUntil,
                                   locale: app.profile.language.locale)
                }
            }
            if let check = place.avgCheckKZT, check > 0 {
                FactRow(systemImage: "creditcard") {
                    Text("place.avg_check \(formatter.format(kzt: check))", bundle: .module)
                }
            }
            if let entry = place.entryPriceKZT {
                FactRow(systemImage: "ticket") {
                    if entry == 0 {
                        Text("place.entry_free", bundle: .module)
                    } else {
                        Text("place.entry_price \(formatter.format(kzt: entry))", bundle: .module)
                    }
                }
            }
            if let minutes = detail?.visitDurationMinutes {
                FactRow(systemImage: "hourglass") {
                    Text("place.visit_duration \(Self.duration(minutes))", bundle: .module)
                }
            }
        }
        .font(JoLFont.text(16, weight: .medium))
        .foregroundStyle(JoLColor.text)
    }

    private func load() async {
        failed = false
        do {
            let loaded = try await app.repository.place(id: summary.id, language: app.profile.language)
            detail = loaded.value
            fromCache = loaded.fromCache
        } catch {
            failed = detail == nil
        }
    }

    static func duration(_ minutes: Int) -> String {
        let formatter = DateComponentsFormatter()
        formatter.allowedUnits = minutes >= 60 ? [.hour, .minute] : [.minute]
        formatter.unitsStyle = .short
        return formatter.string(from: TimeInterval(minutes * 60)) ?? "\(minutes)"
    }
}

// MARK: - Pieces

private struct FactRow<Content: View>: View {
    let systemImage: String
    @ViewBuilder let content: Content

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            Image(systemName: systemImage)
                .foregroundStyle(JoLColor.olive)
                .frame(width: 22)
            content
        }
    }
}

private struct FlowBadges: View {
    let summary: PlaceSummary

    var body: some View {
        HStack(spacing: 6) {
            if let segment = summary.segment {
                Badge(Text(.dynamic("segment.\(segment.rawValue)"), bundle: .module),
                      foreground: JoLColor.accent, background: JoLColor.accentSoft)
            }
            Badge(Text(.dynamic("weather.\(summary.weatherType.rawValue)"), bundle: .module))
            if summary.isDayTrip {
                Badge(Text("place.day_trip", bundle: .module),
                      foreground: JoLColor.text, background: JoLColor.sand)
            }
        }
    }
}

private struct OpenStatusText: View {
    let isOpen: Bool
    let until: Date?
    let locale: Locale

    var body: some View {
        if let until {
            let time = Self.format(until, locale: locale)
            if isOpen {
                Text("place.open_until \(time)", bundle: .module).foregroundStyle(JoLColor.olive)
            } else {
                Text("place.closed_opens \(time)", bundle: .module).foregroundStyle(JoLColor.accent)
            }
        } else {
            Text(.dynamic(isOpen ? "place.open_now" : "place.closed_now"), bundle: .module)
                .foregroundStyle(isOpen ? JoLColor.olive : JoLColor.accent)
        }
    }

    /// Times are Almaty local time; adds the weekday when it is not today.
    static func format(_ date: Date, locale: Locale) -> String {
        var calendar = Calendar(identifier: .gregorian)
        let almaty = TimeZone(identifier: "Asia/Almaty") ?? .current
        calendar.timeZone = almaty
        var style = Date.FormatStyle(date: .omitted, time: .shortened, locale: locale, calendar: calendar,
                                     timeZone: almaty)
        if !calendar.isDate(date, inSameDayAs: .now) {
            style = style.weekday(.abbreviated)
        }
        return date.formatted(style)
    }
}

private struct HoursSection: View {
    let detail: PlaceDetail
    let locale: Locale

    var body: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.s) {
            Text("place.hours", bundle: .module).font(JoLFont.sectionTitle)
            VStack(spacing: 6) {
                ForEach(detail.weeklyHours) { day in
                    HStack {
                        Text(Self.weekdayName(day.weekday, locale: locale))
                            .fontWeight(day.weekday == Self.todayWeekday ? .bold : .regular)
                        Spacer()
                        if day.isClosed {
                            Text("place.closed_day", bundle: .module).foregroundStyle(JoLColor.textSecondary)
                        } else {
                            Text(day.intervals.map { "\($0.opens)–\($0.closes)" }.joined(separator: ", "))
                                .monospacedDigit()
                        }
                    }
                    .font(JoLFont.text(15, weight: day.weekday == Self.todayWeekday ? .bold : .regular))
                }
            }
            .jolCard()
        }
    }

    /// 1 = Monday … 7 = Sunday, in Almaty.
    static var todayWeekday: Int {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Asia/Almaty") ?? .current
        let weekday = calendar.component(.weekday, from: .now)  // 1 = Sunday
        return weekday == 1 ? 7 : weekday - 1
    }

    static func weekdayName(_ weekday: Int, locale: Locale) -> String {
        let formatter = DateFormatter()
        formatter.locale = locale
        let symbols = formatter.standaloneWeekdaySymbols ?? []  // Sunday first
        guard symbols.count == 7 else { return "\(weekday)" }
        return symbols[weekday % 7].capitalized(with: locale)
    }
}

private struct DishesSection: View {
    let dishes: [Dish]

    var body: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.s) {
            Text("place.dishes", bundle: .module).font(JoLFont.sectionTitle)
            ForEach(dishes) { dish in
                VStack(alignment: .leading, spacing: 2) {
                    Text(dish.name).font(JoLFont.bodyStrong)
                    if let text = dish.description {
                        Text(text)
                            .font(JoLFont.text(14))
                            .foregroundStyle(JoLColor.textSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .jolCard()
            }
        }
    }
}

private struct InfoSection: View {
    struct Row: Identifiable {
        let icon: String
        let text: String
        let url: URL?
        var id: String { icon }
    }

    let detail: PlaceDetail

    private var rows: [Row] {
        var rows: [Row] = []
        if let address = detail.address {
            rows.append(Row(icon: "mappin.and.ellipse", text: address, url: nil))
        }
        if let phone = detail.phone {
            let digits = phone.filter { "+0123456789".contains($0) }
            rows.append(Row(icon: "phone", text: phone, url: URL(string: "tel:\(digits)")))
        }
        if let website = detail.website {
            rows.append(Row(icon: "globe", text: website.host() ?? website.absoluteString, url: website))
        }
        if let altitude = detail.altitudeMeters {
            rows.append(Row(icon: "mountain.2", text: "\(altitude) m", url: nil))
        }
        return rows
    }

    var body: some View {
        if !rows.isEmpty {
            VStack(alignment: .leading, spacing: 12) {
                ForEach(rows) { row in
                    HStack(spacing: 12) {
                        Image(systemName: row.icon).foregroundStyle(JoLColor.olive).frame(width: 22)
                        if let url = row.url {
                            Link(row.text, destination: url).foregroundStyle(JoLColor.accent)
                        } else {
                            Text(row.text)
                        }
                    }
                }
            }
            .font(JoLFont.text(15, weight: .medium))
            .jolCard()
        }
    }
}

private struct OfflineNote: View {
    var body: some View {
        Label { Text("common.offline_data", bundle: .module) } icon: { Image(systemName: "icloud.slash") }
            .font(JoLFont.caption)
            .foregroundStyle(JoLColor.textSecondary)
    }
}

private struct PhotoCarousel: View {
    let urls: [URL]
    let category: PlaceCategory

    var body: some View {
        Group {
            if urls.isEmpty {
                PlaceThumbnail(url: nil, category: category)
            } else {
                TabView {
                    ForEach(urls, id: \.self) { url in
                        PlaceThumbnail(url: url, category: category)
                    }
                }
                .tabViewStyle(.page(indexDisplayMode: urls.count > 1 ? .automatic : .never))
            }
        }
        .frame(height: 240)
        .clipShape(RoundedRectangle(cornerRadius: JoLRadius.cardLarge, style: .continuous))
        .padding(.top, JoLSpacing.s)
    }
}
