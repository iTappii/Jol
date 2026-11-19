import JoLDomain
import JoLMap
import JoLUI
import SwiftUI

/// A day of the plan: map, weather banner slot, then the timeline with the transfers between
/// stops. From here the tourist marks points visited / skipped, replaces or removes them, moves
/// them to another day, picks how to get between stops and asks "how to get there" (SSOT §4, §10).
/// The same screen is the "Today" tab.
struct DayPlanView: View {
    @Environment(AppModel.self) private var app
    let dayID: Int

    @State private var selectedID: Int?
    @State private var replacing: TripItem?
    @State private var directionsFor: TripItem?
    @State private var errorText: LocalizedStringKey?
    @State private var errorVerbatim: String?
    @State private var busy = false

    private var day: TripDay? { app.trip?.days.first { $0.id == dayID } }

    var body: some View {
        Group {
            if let day { content(day) } else { Color.clear }
        }
        .jolScreenBackground()
        .navigationTitle(title)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .topBarTrailing) { dayMenu } }
        .sheet(item: $replacing) { item in
            if let day {
                ReplaceSheet(item: item, day: day)
                    .environment(app)
                    .environment(\.locale, app.profile.language.locale)
                    .presentationDetents([.medium, .large])
            }
        }
        .sheet(item: $directionsFor) { item in
            if let day {
                DirectionsSheet(item: item, previous: previous(of: item, in: day),
                                segment: app.trip?.budget.segment ?? .mid)
                    .environment(app)
                    .environment(\.locale, app.profile.language.locale)
                    .presentationDetents([.medium, .large])
            }
        }
        .onAppear { app.analytics.track(.screen("day_plan")) }
        .task { await app.refreshProposals() }
    }

    private func content(_ day: TripDay) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: JoLSpacing.m) {
                map(day)
                WeatherBanner(weather: day.weather)
                if let proposal = app.proposals.rainBanner(forDay: day.id) {
                    RainSuggestionBanner(proposal: proposal)
                }
                if !app.isOnline || !app.pending.isEmpty { OfflineBanner(pending: app.pending.ops.count) }
                if let notice = app.syncNotice { SyncNoticeBanner(notice: notice) { app.syncNotice = nil } }
                if let errorVerbatim {
                    Text(verbatim: errorVerbatim).font(JoLFont.caption).foregroundStyle(JoLColor.accent)
                } else if let errorText {
                    Text(errorText, bundle: .module).font(JoLFont.caption).foregroundStyle(JoLColor.accent)
                }
                Text(verbatim: day.themeLabel).font(JoLFont.body).foregroundStyle(JoLColor.textSecondary)
                ForEach(app.trip?.warnings.filter { $0.day == day.index } ?? []) { warning in
                    Label { Text(warning.message).font(JoLFont.caption) } icon: {
                        Image(systemName: "exclamationmark.triangle.fill")
                    }
                    .foregroundStyle(JoLColor.accent)
                }
                ForEach(day.items) { item in
                    ItemCard(item: item, otherDays: otherDays(of: day), selected: selectedID == item.id,
                             onMark: { mark($0, item, day) }, onReplace: { replacing = item },
                             onRemove: { run(.remove(item: item.id, day: day.id)) },
                             onMove: { run(.move(item: item.id, from: day.id, to: $0)) },
                             onDirections: { directionsFor = item })
                        .onTapGesture { selectedID = item.id }
                    if let leg = item.legToNext {
                        LegRow(leg: leg) { mode in
                            run(PlanEditOp(kind: .setLegMode, dayID: day.id, itemID: item.id, mode: mode))
                        }
                    }
                }
                if day.items.isEmpty {
                    Text("day.empty", bundle: .module).font(JoLFont.body).foregroundStyle(JoLColor.textSecondary)
                }
            }
            .padding(JoLSpacing.edge)
        }
        .overlay(alignment: .top) { if busy { ProgressView().padding(.top, JoLSpacing.s) } }
    }

    @ViewBuilder
    private func map(_ day: TripDay) -> some View {
        if let config = app.config, let first = day.items.first {
            PlacesMapView(
                styleURL: config.styleURL(for: app.profile.language),
                center: first.place.coordinate, zoom: 12,
                places: day.items.map(\.place), selectedID: selectedID.flatMap { id in
                    day.items.first { $0.id == id }?.place.id
                },
                onSelect: { placeID in selectedID = day.items.first { $0.place.id == placeID }?.id }
            )
            .frame(height: 220)
            .clipShape(RoundedRectangle(cornerRadius: JoLRadius.card, style: .continuous))
        }
    }

    private var dayMenu: some View {
        Menu {
            if let day {
                Button { run(.init(kind: .rebuild, dayID: day.id)) } label: {
                    Label { Text("day.rebuild", bundle: .module) } icon: { Image(systemName: "arrow.triangle.2.circlepath") }
                }
                Menu {
                    ForEach([TravelMode.walk, .transit, .taxi, .car], id: \.self) { mode in
                        Button { run(.init(kind: .setDayMode, dayID: day.id, mode: mode)) } label: {
                            Text(.dynamic("mode.\(mode.rawValue)"), bundle: .module)
                        }
                    }
                    Button { run(.init(kind: .setDayMode, dayID: day.id)) } label: {
                        Text("day.mode.auto", bundle: .module)
                    }
                } label: {
                    Label { Text("day.mode", bundle: .module) } icon: { Image(systemName: "figure.walk.motion") }
                }
                Menu {
                    ForEach(BudgetSegment.allCases) { segment in
                        Button { run(.init(kind: .setSegment, dayID: day.id, segment: segment)) } label: {
                            Text(.dynamic("segment.\(segment.rawValue)"), bundle: .module)
                        }
                    }
                } label: {
                    Label { Text("day.segment", bundle: .module) } icon: { Image(systemName: "banknote") }
                }
            }
        } label: {
            Image(systemName: "ellipsis.circle")
        }
        .accessibilityLabel(Text("day.menu", bundle: .module))
    }

    private var title: Text {
        if let date = day?.parsedDate {
            return Text(date, format: .dateTime.weekday(.wide).day().month(.abbreviated))
        }
        return Text("trip.day.number \((day?.index ?? 0) + 1)", bundle: .module)
    }

    private func otherDays(of day: TripDay) -> [TripDay] { (app.trip?.days ?? []).filter { $0.id != day.id } }

    private func previous(of item: TripItem, in day: TripDay) -> TripItem? {
        guard let at = day.items.firstIndex(where: { $0.id == item.id }), at > 0 else { return nil }
        return day.items[at - 1]
    }

    private func mark(_ status: TripItemStatus, _ item: TripItem, _ day: TripDay) {
        run(.mark(status, item: item.id, day: day.id))
    }

    private func run(_ op: PlanEditOp) {
        Task {
            busy = true
            errorText = nil
            errorVerbatim = nil
            defer { busy = false }
            do {
                try await app.apply(op)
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
}

// MARK: - Pieces

private struct ItemCard: View {
    @Environment(AppModel.self) private var app
    let item: TripItem
    let otherDays: [TripDay]
    let selected: Bool
    let onMark: (TripItemStatus) -> Void
    let onReplace: () -> Void
    let onRemove: () -> Void
    let onMove: (Int) -> Void
    let onDirections: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: JoLSpacing.m) {
            Text(verbatim: TimeFormat.clock(item.startMinute))
                .font(JoLFont.text(15, weight: .bold))
                .monospacedDigit()
                .frame(width: 52, alignment: .leading)
            VStack(alignment: .leading, spacing: 4) {
                HStack {
                    Image(systemName: icon).foregroundStyle(item.status == .visited ? JoLColor.olive : JoLColor.accent)
                    Text(verbatim: item.place.name)
                        .font(JoLFont.bodyStrong)
                        .strikethrough(item.status == .skipped)
                }
                Text(verbatim: item.reason).font(JoLFont.caption).foregroundStyle(JoLColor.textSecondary)
                HStack(spacing: JoLSpacing.s) {
                    Text("trip.item.until \(TimeFormat.clock(item.endMinute))", bundle: .module)
                    if item.costKZT > 0 { Text(verbatim: app.priceFormatter.format(kzt: item.costKZT)) }
                    if item.status == .visited { Text("item.visited", bundle: .module).foregroundStyle(JoLColor.olive) }
                    if item.status == .skipped { Text("item.skipped", bundle: .module) }
                }
                .font(JoLFont.caption)
                .foregroundStyle(JoLColor.textSecondary)
            }
            Spacer(minLength: 0)
            Menu {
                if item.status == .planned {
                    Button { onMark(.visited) } label: {
                        Label { Text("item.mark_visited", bundle: .module) } icon: { Image(systemName: "checkmark.circle") }
                    }
                    Button { onMark(.skipped) } label: {
                        Label { Text("item.mark_skipped", bundle: .module) } icon: { Image(systemName: "forward") }
                    }
                } else {
                    Button { onMark(.planned) } label: {
                        Label { Text("item.mark_planned", bundle: .module) } icon: { Image(systemName: "arrow.uturn.backward") }
                    }
                }
                Button(action: onDirections) {
                    Label { Text("item.directions", bundle: .module) } icon: { Image(systemName: "arrow.triangle.turn.up.right.diamond") }
                }
                if item.status == .planned {
                    Button(action: onReplace) {
                        Label { Text("item.replace", bundle: .module) } icon: { Image(systemName: "arrow.left.arrow.right") }
                    }
                    if !otherDays.isEmpty {
                        Menu {
                            ForEach(otherDays) { target in
                                Button { onMove(target.id) } label: { Text(dayTitle(target)) }
                            }
                        } label: {
                            Label { Text("item.move", bundle: .module) } icon: { Image(systemName: "calendar.badge.plus") }
                        }
                    }
                }
                Button(role: .destructive, action: onRemove) {
                    Label { Text("item.remove", bundle: .module) } icon: { Image(systemName: "trash") }
                }
            } label: {
                Image(systemName: "ellipsis")
                    .font(.title3.weight(.bold))
                    .foregroundStyle(JoLColor.textSecondary)
                    .frame(width: JoLSize.minTap, height: JoLSize.minTap)
            }
            .accessibilityLabel(Text("item.menu", bundle: .module))
        }
        .padding(JoLSpacing.m)
        .opacity(item.status == .skipped ? 0.6 : 1)
        .jolCard()
        .overlay(
            RoundedRectangle(cornerRadius: JoLRadius.card, style: .continuous)
                .stroke(selected ? JoLColor.accent : .clear, lineWidth: 2)
        )
    }

    private var icon: String {
        if item.status == .visited { return "checkmark.circle.fill" }
        return item.kind == .meal ? "fork.knife" : "mappin.circle.fill"
    }

    private func dayTitle(_ day: TripDay) -> String {
        if let date = day.parsedDate {
            return date.formatted(.dateTime.weekday(.wide).day().month(.abbreviated))
        }
        return String(localized: "trip.day.number \(day.index + 1)", bundle: .module)
    }
}

/// Between two stops: the way of getting there and the time. Tapping picks another way
/// (needs the server: the day is re-planned).
private struct LegRow: View {
    let leg: TripLeg
    let onPick: (TravelMode) -> Void

    var body: some View {
        Menu {
            ForEach([TravelMode.walk, .transit, .taxi, .car], id: \.self) { mode in
                Button { onPick(mode) } label: { Text(.dynamic("mode.\(mode.rawValue)"), bundle: .module) }
            }
        } label: {
            HStack(spacing: JoLSpacing.s) {
                Image(systemName: symbol)
                Text("trip.leg.minutes \(leg.minutes)", bundle: .module)
                Text("trip.leg.approximate", bundle: .module)
                Image(systemName: "chevron.down").font(.caption2)
            }
            .font(JoLFont.caption)
            .foregroundStyle(JoLColor.textSecondary)
        }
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

/// The slot for the weather banner (phase 4 puts the rain / heat advice here).
struct WeatherBanner: View {
    let weather: TripWeather

    var body: some View {
        HStack(spacing: JoLSpacing.s) {
            WeatherIcon(condition: weather.condition).font(.system(size: 22))
            if let high = weather.tempMax {
                Text(verbatim: "\(Int(high.rounded()))°").font(JoLFont.bodyStrong)
            }
            if !weather.isForecast {
                Text("trip.day.typical", bundle: .module).font(JoLFont.caption).foregroundStyle(JoLColor.textSecondary)
            }
            Spacer()
        }
        .padding(JoLSpacing.m)
        .jolCard()
    }
}

private struct OfflineBanner: View {
    let pending: Int

    var body: some View {
        Label {
            if pending > 0 {
                Text("offline.pending \(pending)", bundle: .module)
            } else {
                Text("offline.banner", bundle: .module)
            }
        } icon: { Image(systemName: "wifi.slash") }
            .font(JoLFont.caption)
            .foregroundStyle(JoLColor.textSecondary)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(JoLSpacing.s)
            .background(JoLColor.sand, in: RoundedRectangle(cornerRadius: JoLRadius.card, style: .continuous))
    }
}

private struct SyncNoticeBanner: View {
    let notice: SyncNotice
    let onDismiss: () -> Void

    var body: some View {
        HStack {
            switch notice {
            case .conflict: Text("sync.conflict", bundle: .module)
            case .rejected(let message): Text(verbatim: message)
            }
            Spacer()
            Button(action: onDismiss) { Image(systemName: "xmark") }
        }
        .font(JoLFont.caption)
        .foregroundStyle(JoLColor.accent)
        .padding(JoLSpacing.s)
        .background(JoLColor.accentSoft, in: RoundedRectangle(cornerRadius: JoLRadius.card, style: .continuous))
    }
}
