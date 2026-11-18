import CoreLocation
import JoLDomain
import JoLUI
import MapLibre
import SwiftUI
import UIKit

/// MapLibre Native on our OSM vector tiles (SSOT §7) with JoL place pins.
public struct PlacesMapView: UIViewRepresentable {
    let styleURL: URL
    let center: Coordinate
    let zoom: Double
    let places: [PlaceSummary]
    let selectedID: Int?
    let onSelect: (Int?) -> Void

    public init(styleURL: URL, center: Coordinate, zoom: Double, places: [PlaceSummary],
                selectedID: Int?, onSelect: @escaping (Int?) -> Void) {
        self.styleURL = styleURL
        self.center = center
        self.zoom = zoom
        self.places = places
        self.selectedID = selectedID
        self.onSelect = onSelect
    }

    public func makeCoordinator() -> Coordinator { Coordinator() }

    public func makeUIView(context: Context) -> MLNMapView {
        let map = MLNMapView(frame: .zero, styleURL: styleURL)
        map.delegate = context.coordinator
        map.setCenter(CLLocationCoordinate2D(latitude: center.latitude, longitude: center.longitude),
                      zoomLevel: zoom, animated: false)
        map.minimumZoomLevel = 6
        map.maximumZoomLevel = 18
        map.compassViewPosition = .topRight
        map.logoView.isHidden = false
        map.attributionButtonPosition = .bottomLeft
        map.showsUserLocation = false  // location is asked for only when needed (phase 3)
        let tap = UITapGestureRecognizer(target: context.coordinator,
                                         action: #selector(Coordinator.handleTap(_:)))
        for recognizer in map.gestureRecognizers ?? [] where recognizer is UITapGestureRecognizer {
            tap.require(toFail: recognizer)
        }
        map.addGestureRecognizer(tap)
        context.coordinator.mapView = map
        return map
    }

    public func updateUIView(_ map: MLNMapView, context: Context) {
        let coordinator = context.coordinator
        coordinator.onSelect = onSelect
        if map.styleURL != styleURL {
            map.styleURL = styleURL
        }
        coordinator.update(places: places, selectedID: selectedID)
    }

    @MainActor
    public final class Coordinator: NSObject {
        weak var mapView: MLNMapView?
        var onSelect: (Int?) -> Void = { _ in }
        private var places: [PlaceSummary] = []
        private var selectedID: Int?
        private var styleReady = false

        static let sourceID = "jol-places"
        static let selectedSourceID = "jol-selected"
        static let pinLayerIDs = ["jol-pins-culture", "jol-pins-nature", "jol-pins-food"]

        func update(places: [PlaceSummary], selectedID: Int?) {
            let placesChanged = places != self.places
            self.places = places
            self.selectedID = selectedID
            guard styleReady, let style = mapView?.style else { return }
            if placesChanged, let source = style.source(withIdentifier: Self.sourceID) as? MLNShapeSource {
                source.shape = Self.collection(places)
            }
            if let selected = style.source(withIdentifier: Self.selectedSourceID) as? MLNShapeSource {
                selected.shape = Self.collection(places.filter { $0.id == selectedID })
            }
        }

        func installLayers(in style: MLNStyle) {
            let source = MLNShapeSource(identifier: Self.sourceID, shape: Self.collection(places))
            let selected = MLNShapeSource(identifier: Self.selectedSourceID,
                                          shape: Self.collection(places.filter { $0.id == selectedID }))
            style.addSource(source)
            style.addSource(selected)

            let groups: [(String, String, UIColor)] = [
                (Self.pinLayerIDs[0], "culture", UIColor(hex: 0xA4431F)),
                (Self.pinLayerIDs[1], "nature", UIColor(hex: 0x3E5B3A)),
                (Self.pinLayerIDs[2], "food", UIColor(hex: 0xD9A441)),
            ]
            for (id, group, color) in groups {
                let layer = MLNCircleStyleLayer(identifier: id, source: source)
                layer.predicate = NSPredicate(format: "group == %@", group)
                layer.circleColor = NSExpression(forConstantValue: color)
                layer.circleRadius = NSExpression(
                    forMLNInterpolating: .zoomLevelVariable, curveType: .linear, parameters: nil,
                    stops: NSExpression(forConstantValue: [9: 4, 13: 7, 16: 10])
                )
                layer.circleStrokeColor = NSExpression(forConstantValue: UIColor.white)
                layer.circleStrokeWidth = NSExpression(forConstantValue: 2)
                style.addLayer(layer)
            }

            let halo = MLNCircleStyleLayer(identifier: "jol-selected-halo", source: selected)
            halo.circleColor = NSExpression(forConstantValue: UIColor(hex: 0xA4431F))
            halo.circleOpacity = NSExpression(forConstantValue: 0.25)
            halo.circleRadius = NSExpression(forConstantValue: 20)
            style.addLayer(halo)
            let dot = MLNCircleStyleLayer(identifier: "jol-selected-dot", source: selected)
            dot.circleColor = NSExpression(forConstantValue: UIColor(hex: 0xA4431F))
            dot.circleRadius = NSExpression(forConstantValue: 11)
            dot.circleStrokeColor = NSExpression(forConstantValue: UIColor.white)
            dot.circleStrokeWidth = NSExpression(forConstantValue: 3)
            style.addLayer(dot)

            let labels = MLNSymbolStyleLayer(identifier: "jol-labels", source: source)
            labels.minimumZoomLevel = 13
            labels.text = NSExpression(forKeyPath: "name")
            labels.textFontNames = NSExpression(forConstantValue: ["Noto Sans Medium"])
            labels.textFontSize = NSExpression(forConstantValue: 12)
            labels.textColor = NSExpression(forConstantValue: UIColor(hex: 0x2B2118))
            labels.textHaloColor = NSExpression(forConstantValue: UIColor(hex: 0xFBF4E8))
            labels.textHaloWidth = NSExpression(forConstantValue: 1.5)
            labels.textOffset = NSExpression(forConstantValue: NSValue(cgVector: CGVector(dx: 0, dy: 1.3)))
            labels.textOptional = NSExpression(forConstantValue: true)
            style.addLayer(labels)
            styleReady = true
        }

        @objc func handleTap(_ gesture: UITapGestureRecognizer) {
            guard let map = mapView else { return }
            let point = gesture.location(in: map)
            let rect = CGRect(x: point.x - 18, y: point.y - 18, width: 36, height: 36)
            let features = map.visibleFeatures(in: rect, styleLayerIdentifiers: Set(Self.pinLayerIDs))
            let id = features.compactMap { ($0.attribute(forKey: "id") as? NSNumber)?.intValue }.first
            onSelect(id)
        }

        static func group(for category: PlaceCategory) -> String {
            switch category {
            case .restaurant, .cafe, .bar, .market: "food"
            case .nature, .park, .viewpoint, .skiResort, .cableCar: "nature"
            default: "culture"
            }
        }

        static func collection(_ places: [PlaceSummary]) -> MLNShapeCollectionFeature {
            let features: [MLNPointFeature] = places.map { place in
                let f = MLNPointFeature()
                f.coordinate = CLLocationCoordinate2D(latitude: place.coordinate.latitude,
                                                      longitude: place.coordinate.longitude)
                f.attributes = [
                    "id": NSNumber(value: place.id),
                    "name": place.name,
                    "group": group(for: place.category),
                ]
                return f
            }
            return MLNShapeCollectionFeature(shapes: features)
        }
    }
}

extension PlacesMapView.Coordinator: @preconcurrency MLNMapViewDelegate {
    public func mapView(_ mapView: MLNMapView, didFinishLoading style: MLNStyle) {
        styleReady = false
        installLayers(in: style)
    }
}
