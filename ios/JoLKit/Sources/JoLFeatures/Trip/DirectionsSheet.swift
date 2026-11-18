import JoLDomain
import JoLUI
import SwiftUI

/// "Как добраться" (SSOT §7): from here or from the previous stop; walk to the stop, the route
/// number and stops, transfers, total time and price. When the server only has an estimate the
/// screen says so. Far places (Charyn, Kolsai) come with tour / transfer / taxi options.
struct DirectionsSheet: View {
    @Environment(AppModel.self) private var app
    @Environment(\.dismiss) private var dismiss
    let item: TripItem
    /// The previous stop of the day, if any.
    let previous: TripItem?
    let segment: BudgetSegment

    private enum Origin: Hashable { case here, previous }

    @State private var origin: Origin = .here
    @State private var mode = "transit"
    @State private var result: Directions?
    @State private var loading = false
    @State private var failure: Failure?
    @State private var location = LocationProvider()

    private enum Failure { case noLocation, network }
    private struct LoadKey: Hashable {
        let origin: Origin
        let mode: String
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: JoLSpacing.m) {
                    Text(verbatim: item.place.name).font(JoLFont.sectionTitle)
                    if previous != nil {
                        Picker("", selection: $origin) {
                            Text("directions.from_here", bundle: .module).tag(Origin.here)
                            Text("directions.from_previous", bundle: .module).tag(Origin.previous)
                        }
                        .pickerStyle(.segmented)
                    }
                    Picker("", selection: $mode) {
                        Text("directions.mode.transit", bundle: .module).tag("transit")
                        Text("directions.mode.walk", bundle: .module).tag("walk")
                        Text("directions.mode.taxi", bundle: .module).tag("taxi")
                    }
                    .pickerStyle(.segmented)
                    content
                }
                .padding(JoLSpacing.edge)
            }
            .jolScreenBackground()
            .navigationTitle(Text("directions.title", bundle: .module))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button { dismiss() } label: { Text("common.close", bundle: .module) }
                }
            }
            .task(id: LoadKey(origin: origin, mode: mode)) { await load() }
        }
    }

    @ViewBuilder
    private var content: some View {
        if loading {
            ProgressView().frame(maxWidth: .infinity).padding(.top, JoLSpacing.l)
        } else if let failure {
            Text(failure == .noLocation ? LocalizedStringKey("directions.no_location") : LocalizedStringKey("directions.failed"),
                 bundle: .module)
                .font(JoLFont.body)
                .foregroundStyle(JoLColor.textSecondary)
        } else if let result {
            summary(result)
            if result.advice == "no_transit" {
                Text("directions.no_transit", bundle: .module)
                    .font(JoLFont.body)
                    .foregroundStyle(JoLColor.textSecondary)
            }
            if !result.steps.isEmpty {
                VStack(alignment: .leading, spacing: JoLSpacing.s) {
                    ForEach(result.steps) { StepRow(step: $0) }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(JoLSpacing.m)
                .jolCard()
            }
            if !result.options.isEmpty { options(result.options) }
        }
    }

    private func summary(_ result: Directions) -> some View {
        VStack(alignment: .leading, spacing: JoLSpacing.xs) {
            HStack(alignment: .firstTextBaseline) {
                Text("trip.leg.minutes \(result.minutes)", bundle: .module).font(JoLFont.text(26, weight: .heavy))
                Spacer()
                if result.costKZT > 0 {
                    Text(verbatim: app.priceFormatter.format(kzt: result.costKZT)).font(JoLFont.bodyStrong)
                }
            }
            if result.estimated {
                Text("directions.estimated", bundle: .module)
                    .font(JoLFont.caption)
                    .foregroundStyle(JoLColor.textSecondary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(JoLSpacing.m)
        .jolCard()
    }

    private func options(_ options: [DirectionOption]) -> some View {
        VStack(alignment: .leading, spacing: JoLSpacing.s) {
            Text("directions.options", bundle: .module).font(JoLFont.bodyStrong)
            ForEach(options) { option in
                HStack {
                    Text(.dynamic("directions.option.\(option.mode)"), bundle: .module)
                    Spacer()
                    Text("trip.leg.minutes \(option.minutes)", bundle: .module)
                    Text(verbatim: app.priceFormatter.format(kzt: option.costKZT)).font(JoLFont.bodyStrong)
                }
                .font(JoLFont.body)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(JoLSpacing.m)
        .jolCard()
    }

    private func load() async {
        loading = true
        failure = nil
        defer { loading = false }
        let start: Coordinate?
        switch origin {
        case .here: start = await location.current()
        case .previous: start = previous?.place.coordinate
        }
        guard let start else {
            failure = .noLocation
            return
        }
        do {
            let found = try await app.api.directions(from: start, toPlace: item.place.id, mode: mode,
                                                     segment: segment)
            result = found
            app.analytics.track(.directionsOpened(mode: mode, estimated: found.estimated))
        } catch {
            failure = .network
        }
    }
}

private struct StepRow: View {
    let step: DirectionStep

    var body: some View {
        HStack(alignment: .top, spacing: JoLSpacing.s) {
            Image(systemName: symbol).frame(width: 24).foregroundStyle(JoLColor.accent)
            VStack(alignment: .leading, spacing: 2) {
                title
                Text("trip.leg.minutes \(step.minutes)", bundle: .module)
                    .font(JoLFont.caption)
                    .foregroundStyle(JoLColor.textSecondary)
            }
        }
    }

    @ViewBuilder
    private var title: some View {
        switch step.kind {
        case "ride":
            if let line = step.line {
                Text("directions.step.ride_line \(line)", bundle: .module).font(JoLFont.bodyStrong)
            } else {
                Text("directions.step.ride", bundle: .module).font(JoLFont.bodyStrong)
            }
            if let from = step.fromStop, let to = step.toStop {
                Text(verbatim: "\(from) → \(to)").font(JoLFont.caption)
            }
            if let stops = step.stops {
                Text("directions.step.stops \(stops)", bundle: .module).font(JoLFont.caption)
            }
        case "drive":
            Text("directions.step.drive", bundle: .module).font(JoLFont.bodyStrong)
        default:
            Text("directions.step.walk", bundle: .module).font(JoLFont.bodyStrong)
            if let meters = step.distanceMeters, meters > 0 {
                Text(verbatim: "\(meters) m").font(JoLFont.caption)
            }
        }
    }

    private var symbol: String {
        switch step.kind {
        case "ride": "bus"
        case "drive": "car"
        default: "figure.walk"
        }
    }
}
