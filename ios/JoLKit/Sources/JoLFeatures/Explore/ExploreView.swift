import JoLDomain
import JoLMap
import JoLUI
import SwiftUI

/// "Исследовать": all places on our OSM map with indoor/outdoor, segment and "open now"
/// filters (SSOT §10). Crowd colours, "Тишина", sponsors and events come in later phases.
struct ExploreView: View {
    @Environment(AppModel.self) private var app
    @State private var model = ExploreViewModel()
    @State private var detailPlace: PlaceSummary?

    var body: some View {
        NavigationStack {
            ZStack(alignment: .top) {
                mapLayer.ignoresSafeArea(edges: .top)
                VStack(spacing: JoLSpacing.s) {
                    ExploreFilterBar(model: model)
                    if model.isFromCache {
                        OfflineBadge()
                    }
                    Spacer()
                    if let place = model.selectedPlace {
                        PlacePreviewCard(place: place) { detailPlace = place }
                            .padding(.horizontal, JoLSpacing.edge)
                            .padding(.bottom, JoLSpacing.m)
                            .transition(.move(edge: .bottom).combined(with: .opacity))
                    }
                }
                .animation(.snappy, value: model.selectedID)
            }
            .toolbar(.hidden, for: .navigationBar)
            .sheet(item: $detailPlace) { place in
                PlaceDetailView(summary: place)
                    .presentationDragIndicator(.visible)
                    .presentationCornerRadius(JoLRadius.sheet)
            }
            .task(id: app.profile.language) {
                if app.config == nil { await app.loadConfig() }
                await model.load(repository: app.repository, language: app.profile.language)
            }
            .onAppear { app.analytics.track(.screen("explore")) }
        }
    }

    @ViewBuilder
    private var mapLayer: some View {
        if let config = app.config {
            PlacesMapView(
                styleURL: config.styleURL(for: app.profile.language),
                center: config.center,
                zoom: config.zoom,
                places: model.visiblePlaces,
                selectedID: model.selectedID,
                onSelect: { id in model.selectedID = id }
            )
        } else {
            ZStack {
                JoLColor.background
                switch model.state {
                case .failed:
                    VStack(spacing: JoLSpacing.m) {
                        EmptyStateView(systemImage: "wifi.slash", title: "explore.error.title",
                                       message: "explore.error.message", bundle: .module)
                        Button { Task { await retry() } } label: {
                            Text("common.retry", bundle: .module)
                        }
                        .buttonStyle(.jolPrimary)
                        .padding(.horizontal, JoLSpacing.xl)
                    }
                default:
                    ProgressView { Text("explore.loading", bundle: .module) }
                }
            }
        }
    }

    private func retry() async {
        await app.loadConfig()
        await model.load(repository: app.repository, language: app.profile.language, force: true)
    }
}

private struct ExploreFilterBar: View {
    @Bindable var model: ExploreViewModel

    var body: some View {
        VStack(spacing: JoLSpacing.s) {
            HStack(spacing: JoLSpacing.s) {
                Image(systemName: "magnifyingglass").foregroundStyle(JoLColor.textSecondary)
                TextField(text: $model.filter.query, prompt: Text("explore.search", bundle: .module)) {
                    Text("explore.search", bundle: .module)
                }
                    .font(JoLFont.body)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .submitLabel(.search)
                if !model.filter.query.isEmpty {
                    Button { model.filter.query = "" } label: {
                        Image(systemName: "xmark.circle.fill").foregroundStyle(JoLColor.textSecondary)
                    }
                    .accessibilityLabel(Text("common.clear", bundle: .module))
                }
            }
            .padding(.horizontal, JoLSpacing.m)
            .frame(minHeight: JoLSize.minTap + 4)
            .background(.white, in: RoundedRectangle(cornerRadius: JoLRadius.button, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: JoLRadius.button, style: .continuous).stroke(JoLColor.line))
            .padding(.horizontal, JoLSpacing.edge)

            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: JoLSpacing.s) {
                    Chip("filter.indoor", bundle: .module, systemImage: "building.2",
                         isOn: model.filter.weatherType == .indoor) { model.toggle(.indoor) }
                    Chip("filter.outdoor", bundle: .module, systemImage: "sun.max",
                         isOn: model.filter.weatherType == .outdoor) { model.toggle(.outdoor) }
                    Chip("filter.open_now", bundle: .module, systemImage: "clock",
                         isOn: model.filter.openNow) { model.filter.openNow.toggle() }
                    ForEach(BudgetSegment.allCases) { segment in
                        Chip(.dynamic("segment.\(segment.rawValue)"), bundle: .module,
                             isOn: model.filter.segment == segment) { model.toggle(segment) }
                    }
                }
                .padding(.horizontal, JoLSpacing.edge)
            }
        }
        .padding(.top, JoLSpacing.s)
    }
}

private struct OfflineBadge: View {
    var body: some View {
        Label { Text("common.offline_data", bundle: .module) } icon: { Image(systemName: "icloud.slash") }
            .font(JoLFont.caption)
            .padding(.horizontal, 12)
            .padding(.vertical, 6)
            .foregroundStyle(JoLColor.text)
            .background(JoLColor.sand, in: Capsule())
    }
}

/// Bottom card for the tapped pin; one main action: open the place card.
private struct PlacePreviewCard: View {
    @Environment(AppModel.self) private var app
    let place: PlaceSummary
    let open: () -> Void

    var body: some View {
        Button(action: open) {
            HStack(spacing: JoLSpacing.m) {
                PlaceThumbnail(url: place.photoURL, category: place.category)
                    .frame(width: 72, height: 72)
                VStack(alignment: .leading, spacing: 4) {
                    Text(place.name)
                        .font(JoLFont.sectionTitle)
                        .foregroundStyle(JoLColor.text)
                        .lineLimit(2)
                        .multilineTextAlignment(.leading)
                    PlaceMetaLine(place: place, formatter: app.priceFormatter)
                }
                Spacer(minLength: 0)
                Image(systemName: "chevron.right").foregroundStyle(JoLColor.textSecondary)
            }
            .jolCard()
            .background(JoLColor.background, in: RoundedRectangle(cornerRadius: JoLRadius.card))
            .shadow(color: .black.opacity(0.12), radius: 12, y: 4)
        }
        .buttonStyle(.plain)
    }
}

/// "Museum · Economy · Open now"
struct PlaceMetaLine: View {
    let place: PlaceSummary
    let formatter: PriceFormatter

    var body: some View {
        HStack(spacing: 6) {
            Text(.dynamic("category.\(place.category.rawValue)"), bundle: .module)
            if let segment = place.segment {
                Text("·")
                Text(.dynamic("segment.\(segment.rawValue)"), bundle: .module)
            }
            if let open = place.isOpenNow {
                Text("·")
                Text(.dynamic(open ? "place.open_now" : "place.closed_now"), bundle: .module)
                    .foregroundStyle(open ? JoLColor.olive : JoLColor.accent)
            }
        }
        .font(JoLFont.text(14, weight: .medium))
        .foregroundStyle(JoLColor.textSecondary)
        .lineLimit(1)
    }
}

struct PlaceThumbnail: View {
    let url: URL?
    let category: PlaceCategory

    var body: some View {
        ZStack {
            JoLColor.sand
            if let url {
                AsyncImage(url: url) { image in
                    image.resizable().scaledToFill()
                } placeholder: {
                    Image(systemName: category.symbol).foregroundStyle(JoLColor.textSecondary)
                }
            } else {
                Image(systemName: category.symbol)
                    .font(.title2)
                    .foregroundStyle(JoLColor.accent)
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
    }
}
